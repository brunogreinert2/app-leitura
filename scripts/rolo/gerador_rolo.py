#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
gerador_rolo.py — Pedra Angular

Lê o corpus .md que já alimenta o app (public/livros/ + catalogo.json) e gera
rolos estáticos: um arquivo .html por obra, com o TEXTO ESCRITO NO <body> como
caracteres reais — não dentro de uma string JavaScript.

Por que isso importa: um leitor de URL que não executa JS (curl, crawler, e a
maior parte dos agentes de IA que "leem um link") descarta o conteúdo de
<script>. Texto que só existe dentro de `const CORPUS_MD = \\`...\\`` chega tão
vazio quanto a SPA. Escrito no <body>, chega inteiro.

O JavaScript continua lá, mas só como melhoria: ele LÊ os elementos já
presentes, monta a árvore recolhível e reaproveita os mesmos <p> — o texto
existe uma única vez nos bytes do arquivo.

    legível por humanos, por máquinas e por IA — as três lendo a mesma fonte,
    sem tradução nem duplicação de conteúdo entre elas.

USO
  python gerador_rolo.py --piloto
  python gerador_rolo.py --tudo
  python gerador_rolo.py --colecoes
  python gerador_rolo.py --obra platao-a-republica-grc-john-burnet-1905

Ὁ Διαφορεύς παρῆν
"""
from __future__ import annotations
import argparse, base64, html, json, os, re, shutil, sys
import unicodedata
from collections import Counter
from pathlib import Path

AQUI = Path(__file__).resolve().parent
CORPUS_PADRAO = Path(r"C:\Users\bruno\Claude\Projects\Projeto Pedra Angular\app-leitura\public\livros")
TEMPLATE_PADRAO = AQUI / "rolo_template.html"
SAIDA_PADRAO = AQUI / "rolo"
FONTES_PADRAO = AQUI / "fontes"

# ---------------------------------------------------------------- detecção de escrita
RX_HEBRAICO = re.compile(r"[\u0590-\u05FF]")
RX_GREGO = re.compile(r"[\u0370-\u03FF\u1F00-\u1FFF]")
RX_CIRILICO = re.compile(r"[\u0400-\u04FF]")

# Etiqueta de idioma no fim da linha: `Curto ^eng`. Existe porque a detecção
# por faixa Unicode só separa hebraico, grego e cirílico — português, inglês e
# latim dividem o alfabeto e, numa linha curta, nada os distingue. É a mesma
# convenção do app (src/motor/idioma.ts, CODIGOS) e a lista aqui tem de ficar
# IGUAL à de lá: é o MESMO arquivo .md sendo lido nas duas superfícies, e uma
# lista que diverge faz o rolo e o app lerem o mesmo texto em vozes diferentes.
#
# A lista é FECHADA de propósito. Qualquer outra âncora continua sendo endereço
# de passagem, como sempre foi; se fosse aberta, um `^ab` qualquer trocaria o
# idioma da linha sem que nada no texto denunciasse o erro.
ETIQUETAS_IDIOMA = {
    "por": "pt-BR", "pt": "pt-BR", "pt-br": "pt-BR",
    "eng": "en", "en": "en",
    "lat": "la", "la": "la",
    "grc": "grc", "ell": "grc", "el": "grc",
    "heb": "he", "he": "he",
    "arc": "arc",
    "rus": "ru", "ru": "ru",
    "deu": "de", "ger": "de", "de": "de",
    "fra": "fr", "fre": "fr", "fr": "fr",
}
RX_ETIQUETA_IDIOMA = re.compile(r"\s*\^([A-Za-z-]{2,6})\s*$")


def etiqueta_idioma(t: str) -> tuple[str, str, str]:
    """(texto sem a etiqueta, lang, dir). Sem etiqueta, devolve o texto intacto."""
    m = RX_ETIQUETA_IDIOMA.search(t)
    if not m:
        return t, "", ""
    lang = ETIQUETAS_IDIOMA.get(m.group(1).lower(), "")
    if not lang:
        return t, "", ""  # âncora comum: é endereço, não idioma
    return t[: m.start()].rstrip(), lang, "rtl" if lang in ("he", "arc") else "ltr"


# Fatia mínima de letras numa escrita para ela mandar na linha inteira.
#
# Sem isto, UM caractere basta. E o ecossistema escreve Φ e Ξ em português o
# tempo todo — os nomes dos próprios botões. O resultado era a página de
# boas-vindas, escrita inteiramente em português, marcada `lang="grc"` e lida
# com voz grega por causa de "o botão Φ (phi grega)". Trinta por cento separa
# uma linha que É grega de uma linha que apenas CITA uma letra grega.
LIMIAR_ESCRITA = 0.30
RX_LETRA = re.compile(r"[^\W\d_]", re.UNICODE)


def idioma_da_linha(t: str, lang_doc: str = "") -> tuple[str, str]:
    """(lang, dir) — mesma heurística do motor, para o HTML já nascer certo.

    A escrita quadrada é certeza; QUAL língua a usa, não: hebraico e aramaico
    dividem o alfabeto. Num arquivo declarado aramaico (`lang_doc == "arc"`),
    letra hebraica é aramaico — mesma regra de `idiomaDoTexto` no motor."""
    letras = len(RX_LETRA.findall(t))
    if not letras:
        return "", "ltr"
    for rx, lang, direcao in (
        (RX_HEBRAICO, "he", "rtl"),
        (RX_GREGO, "grc", "ltr"),
        (RX_CIRILICO, "ru", "ltr"),
    ):
        if len(rx.findall(t)) / letras >= LIMIAR_ESCRITA:
            if lang == "he" and lang_doc == "arc":
                return "arc", direcao
            return lang, direcao
    return "", "ltr"

# ---------------------------------------------------------------- idioma da página
# O front matter usa ISO 639-2/B ("eng", "grc"); o atributo lang do HTML precisa
# de BCP 47 ("en", "grc"). Sem esta tabela o código cai num padrão e a página
# MENTE: um leitor de tela lê inglês com fonética portuguesa. Era o caso de 326
# páginas — inglês é o maior idioma do acervo e não estava no mapa.
#
# O corpus tem grafias mistas para o mesmo idioma ("por" e "pt-BR", "lat" e
# "la"): as duas entram aqui de propósito, porque normalizar 1043 arquivos é
# outro trabalho e a página não pode esperar por ele.
IDIOMAS_BCP47 = {
    "por": "pt-BR", "pt": "pt-BR", "pt-br": "pt-BR",
    "eng": "en", "en": "en",
    "grc": "grc",  # grego ANTIGO — "el" é o moderno, outra fonética
    "ell": "el", "el": "el",
    "lat": "la", "la": "la",
    "heb": "he", "he": "he",
    "arc": "arc",  # aramaico (Targum): escrita quadrada, direita para a esquerda
    "ara": "ar", "ar": "ar",
    "rus": "ru", "ru": "ru",
    "fra": "fr", "fre": "fr", "fr": "fr",
    "deu": "de", "ger": "de", "de": "de",
    "spa": "es", "es": "es",
    "ita": "it", "it": "it",
}

# Código que o mapa não conhece não pode sumir em silêncio: some daqui e
# reaparece como página mentindo o idioma. Relatado no fim da execução.
IDIOMAS_DESCONHECIDOS: dict[str, int] = {}


def _idioma_primario(bruto: str) -> str:
    """'grc, por' -> 'grc'; 'pt-BR/grc' -> 'pt-br'."""
    return re.split(r"[/,;]", bruto.strip())[0].strip().lower()


# O nome do idioma, em português, para o <title> e a descrição: quem busca
# escreve "Hobbes latim", não "Hobbes la". Código sem nome fica sem nome.
NOME_IDIOMA = {
    "pt-BR": "português", "en": "inglês", "grc": "grego antigo", "el": "grego",
    "la": "latim", "he": "hebraico", "arc": "aramaico", "ar": "árabe",
    "ru": "russo", "fr": "francês", "de": "alemão", "es": "espanhol", "it": "italiano",
}


def idioma_bcp47(bruto: str | None) -> str:
    """`language:` do front matter -> atributo lang válido.

    Edição bilíngue ("pt-BR/grc" ou "grc, por") vale pelo idioma primário: os
    trechos na outra escrita já recebem lang próprio por linha, em corpo_html()."""
    if not bruto or not bruto.strip():
        IDIOMAS_DESCONHECIDOS["(sem campo language)"] = (
            IDIOMAS_DESCONHECIDOS.get("(sem campo language)", 0) + 1
        )
        return "pt-BR"
    chave = _idioma_primario(bruto)
    if chave in IDIOMAS_BCP47:
        return IDIOMAS_BCP47[chave]
    IDIOMAS_DESCONHECIDOS[bruto] = IDIOMAS_DESCONHECIDOS.get(bruto, 0) + 1
    return "pt-BR"

# ---------------------------------------------------------------- front matter
def separar_yaml(texto: str) -> tuple[dict, str]:
    """YAML simples (chave: valor). Não usa PyYAML: o front matter do corpus é raso
    e a dependência não se paga."""
    if not texto.startswith("---"):
        return {}, texto
    fim = texto.find("\n---", 3)
    if fim == -1:
        return {}, texto
    bruto = texto[3:fim]
    corpo = texto[fim + 4 :].lstrip("\n")
    meta: dict[str, str] = {}
    chave_lista = None
    for linha in bruto.splitlines():
        # lista em bloco ("translator:" e depois "- Nome"): o esquema do acervo
        # (2026-09-29) escreve assim; vira "a, b", como a lista entre colchetes
        item = re.match(r"^\s*-\s+(.*)$", linha)
        if item and chave_lista:
            v = item.group(1).strip().strip("\"'")
            meta[chave_lista] = f"{meta[chave_lista]}, {v}" if meta.get(chave_lista) else v
            continue
        m = re.match(r"^([A-Za-z_][A-Za-z0-9_]*):\s*(.*)$", linha)
        if not m:
            continue
        chave, valor = m.group(1), m.group(2).strip()
        chave_lista = chave if valor == "" else None
        if valor in ("", "null", "~", "[]", "{}"):
            continue
        if len(valor) > 1 and valor[0] == valor[-1] and valor[0] in "\"'":
            valor = valor[1:-1]
        if valor.startswith("[") and valor.endswith("]"):
            valor = ", ".join(v.strip().strip("\"'") for v in valor[1:-1].split(",") if v.strip())
        meta[chave] = valor
    return meta, corpo

# ---------------------------------------------------------------- markdown inline
# Mesmíssimo padrão de src/motor/remarkBlockAnchors.ts no app. Não é coincidência
# que sejam iguais: é o que garante que o id que o app calcula para um versículo
# seja exatamente o id que existe no rolo. Se um dia divergirem, os links do app
# passam a apontar para o nada — silenciosamente.
# O `_` entrou em 2026-11-13 para os endereços LexML dos textos jurídicos
# (`^art5_cpt_inc2`, `^art8-1_par1`), junto com o ANCHOR_RE do motor. Só se
# acrescentou um sinal: toda âncora que já valia vale igual (LEI 6).
RX_ANCORA = re.compile(r"\s*\^([A-Za-z0-9][A-Za-z0-9_-]*)\s*$")
# O rótulo do dispositivo de lei em negrito, abrindo o parágrafo que tem âncora:
# `**Art. 5º**`, `**Art. 12-B**`, `**Artigo 1**`, `**§ 1º**`, `**Parágrafo
# único.**`, `**II –**` / `**II -**`, `**a)**`, `**1.**`. É o `**5**` do
# versículo na forma do texto jurídico, e ganha o mesmo gesto: um toque copia o
# link da passagem. Mesmo padrão que ROTULO_DISPOSITIVO_RE no motor
# (remarkBlockAnchors.ts); o número puro continua com o RX_VERSICULO, e a Bíblia
# sai byte a byte como saía. O romano com traço é só maiúsculo, para «mix» não
# ser inciso. Os tratados (Marraqueche, a CDPD, a Convenção sobre os Direitos da
# Criança) trazem também `**(a)**`, `**(ii)**`, `**iii)**`, `**VII)**` e
# `**(12)**`; o romano com parêntese é só de i, v e x, até cinco letras.
# Sinais fora do ASCII com \u (N79).
RX_ROTULO_DISPOSITIVO = re.compile(
    r"\*\*("
    r"(?:Art\.|ART\.|Artigo|ARTIGO)\s?[0-9]+(?:\.?[º°o])?(?:-[A-Z])?\.?"
    r"|§\s?[0-9]+(?:\.?[º°o])?(?:-[A-Z])?\.?"
    r"|(?:Parágrafo único|PARÁGRAFO ÚNICO)\.?"
    r"|[IVXLCDM]+(?:-[A-Z])?\s?[–—-]"
    r"|[a-z]\)"
    r"|[0-9]+\."
    r"|\((?:[a-z]|[ivx]{2,5})\)"  # (a) · (ii) · (iv)
    r"|[ivx]{2,5}\)"  # ii) · iii) · iv)
    r"|[IVX]{1,5}\)"  # I) · II) · VII)
    r"|\([0-9]+\)"  # (1) · (12)
    r")\*\*"
)
RX_WIKILINK = re.compile(r"\[\[([^\]|]+?)(?:\|([^\]]+?))?\]\]")
RX_VERSICULO = re.compile(r"\*\*(\d+[a-z]?)\*\*")
RX_ROTULO = re.compile(r"\*\*([A-Za-zÀ-ÿ]{2,12}(?: \([^)]{1,24}\))?)\*\*")
# O RÓTULO SÓ VALE SOZINHO NA LINHA: `**Grego**`, `**Português**`, `**ÉDIPO**`
# em cima do texto que eles anunciam. No meio da frase, a mesma palavra curta
# em negrito é ênfase do autor e sai <strong>, como no app (que não tem rótulo
# nenhum). Até 2026-10-19 o rótulo pegava qualquer negrito de 2 a 12 letras, e
# o «grifos nossos» do Isócrates de Lacerda (nota 12: **conhecimento**,
# **opiniões**) e o `**Fedão** –` do Conversor saíam apagados, em letra de
# máquina. Medido no acervo: 1208 rótulos sozinhos na linha (55 arquivos) e 290
# negritos curtos no meio do texto (16), todos ênfase ou nome de quem fala.
# A GUARDA `(?=[^*\s])` NAO E ZELO: e a lacuna de manuscrito. Sem ela,
# `(*****)` do De Re Publica vira `(<strong>*</strong>)` — o aparato critico
# some e nasce um asterisco em negrito. O motor (`parser/motor/`) e o Gerador
# deixam a lacuna literal; o rolo era o unico que a estragava. Medido em
# 2026-10-05: 94 ocorrencias em 4 arquivos (De Re Publica, De Divinatione).
# `C:/Claude/conferir_enfase.py` roda as duas regras nos mesmos casos e
# reprova divergencia nova.
RX_NEGRITO = re.compile(r"\*\*(?=[^*\s])(.+?)\*\*")
RX_ITALICO = re.compile(r"(?<![\*\w])\*([^*\n]+?)\*(?!\*)")
RX_CODIGO = re.compile(r"`([^`\n]+?)`")
# Marcador canônico literal: [1.1], [327a], [5.a], [48.b2]. NUNCA reformatado —
# vira endereço navegável preservando o literal exato. Idêntico ao MARKER_RE de
# src/motor/remarkMarkers.ts, pelo mesmo motivo da âncora acima.
RX_MARCADOR = re.compile(r"\[((?:\d+(?:[a-z]\d*)?|[A-Za-z][A-Za-z0-9_]*(?=\.\d))(?:\.[0-9a-z_]+)*)\]")
# ^ D26 (2026-09-29): o primeiro nível pode ser um NOME quando vem seguido de
#   nível numérico — [Agis.1.1] (Vidas de Plutarco), [frag_1.1], [praef.1].
#   Colchete editorial ([sic], [diz]) continua fora: exige ".dígito" depois.
# ^ o (?:…)* aceita quantos níveis a tradição tiver: [1.1.1] (livro.capítulo.
#   seção, Plutarco). Até 2026-09-29 era (?:…)? e o terceiro nível ficava
#   texto solto, sem link. Mesma mudança no MARKER_RE do app.
RX_NOTA_REF = re.compile(r"\[\^([A-Za-z0-9\-_]+)\]")
# O COLCHETE QUE NÃO É ENDEREÇO (2026-10-23): `\[582]` no .md é «[582]» como
# texto comum — a data do Diels, a numeração de editor antigo. O RX_MARCADOR
# continua idêntico ao MARKER_RE; quem decide é o que vem ANTES do colchete,
# como no motor (remarkColcheteEscapado em src/motor/remarkMarkers.ts): o `\[`
# vira ESCAPE_DE_COLCHETE + «[», o marcador e a chamada de nota pulam quem tem
# a marca, e a marca sai no fim.
#
# O ESCAPE DO COMMONMARK (2026-10-27): a contrabarra antes de QUALQUER sinal
# de pontuação ASCII faz dele texto comum — `\*`, `\<`, `\_`, `\#`, `\\`… O
# motor do app é remark e sempre soube; o rolo só sabia o colchete, e o
# `[FHG III 2\*]` do Diels saía «2*» no app e «2\*» aqui. O sinal escapado vira
# um GUARDA (uso privado, U+E100 + o código do sinal) que nenhuma regra de
# ênfase, marcador ou nota enxerga, e volta como texto no fim. `\\[2]` é UMA
# contrabarra + marcador, como no motor. Dentro do <code> a contrabarra é
# literal, e os sinais que as regras de ênfase, marcador e nota procuram
# também ficam guardados — o itálico entrava no código. Aceite:
# scripts/rolo/teste_escape.py.
ESCAPE_DE_COLCHETE = "\ue000"
GUARDA_DO_ESCAPE = 0xE100
RX_ESCAPE = re.compile(r"(<code>.*?</code>)|\\(&lt;|&gt;|&amp;|[!-/:-@\[-`{-~])")
RX_SINAL_NO_CODIGO = re.compile(r"[*_\[\]^\\]")
RX_GUARDA = re.compile("[\ue121-\ue17e]")


def _guardar(sinal: str) -> str:
    return chr(GUARDA_DO_ESCAPE + ord(sinal))


def _escape(m: "re.Match[str]") -> str:
    if m.group(1) is not None:
        return RX_SINAL_NO_CODIGO.sub(lambda s: _guardar(s.group(0)), m.group(1))
    sinal = html.unescape(m.group(2))
    if sinal == "[":
        return ESCAPE_DE_COLCHETE + "["
    return _guardar(sinal)


def _devolver(s: str) -> str:
    return RX_GUARDA.sub(
        lambda m: html.escape(chr(ord(m.group(0)) - GUARDA_DO_ESCAPE), quote=False), s)


def _escapado(m: "re.Match[str]") -> bool:
    return m.start() > 0 and m.string[m.start() - 1] == ESCAPE_DE_COLCHETE
# Quebra dura do CommonMark: dois ou mais espaços no fim da linha. O remark do
# app já a respeita — o versículo continua UM parágrafo e a âncora fica no lugar.
# Aqui ela precisa ser lida antes de qualquer rstrip(), senão o sinal se perde e
# cada linha do poema vira um <p> solto, com o id caindo na última em vez da
# primeira. É o caso da Vulgata (28.858 quebras) e de qualquer texto em verso.
RX_QUEBRA_DURA = re.compile(r"\S {2,}$")
RX_VERSO_BLOCO = re.compile(r"^```verso[ \t]*\n(.*?)\n```[ \t]*$", re.M | re.S)
SENTINELA_VERSO = "⁣verso⁣"

def inline(txt: str, marcadores: dict[str, int] | None = None) -> str:
    """Converte uma linha de markdown em HTML. O texto é escapado ANTES de
    qualquer substituição, então nada do corpus pode injetar marcação.

    `marcadores` é o contador compartilhado do arquivo: edições bilíngues
    repetem o mesmo endereço (original e tradução), e a primeira ocorrência
    fica com o id canônico — a mesma regra do app."""

    def marcador(m: "re.Match[str]") -> str:
        literal = m.group(1)
        if _escapado(m):
            return m.group(0)
        if marcadores is None:
            return f'<span class="marcador">[{literal}]</span>'
        n = marcadores.get(literal, 0)
        marcadores[literal] = n + 1
        ident = f"marker-{literal}" if n == 0 else f"marker-{literal}-{n + 1}"
        return f'<span class="marcador" id="{atributo(ident)}">[{literal}]</span>'

    s = html.escape(txt, quote=False)
    s = RX_CODIGO.sub(lambda m: f"<code>{m.group(1)}</code>", s)
    s = RX_ESCAPE.sub(_escape, s)
    s = RX_WIKILINK.sub(
        lambda m: '<a class="wikilink" href="#">{}</a>'.format(m.group(2) or m.group(1)), s
    )
    # O marcador vem ANTES da chamada de nota. Na ordem inversa (até
    # 2026-09-29) a nota [^1] virava <sup>[1]</sup> e esse [1] era lido como
    # marcador canônico: toda nota ganhava um marker-1 falso, que o app nunca
    # teve (N3). Os falsos já publicados viraram apelidos (_apelidos/).
    s = RX_MARCADOR.sub(marcador, s)

    def nota_ref(m: "re.Match[str]") -> str:
        # A chamada de nota tem id próprio (nota-ref-1, nota-ref-1-2 na 2ª vez
        # que o rótulo aparece — a linha da definição): é o alvo exato dos
        # marker-1 falsos de antes, que agora são apelidos dela.
        rotulo = m.group(1)
        if _escapado(m):
            return m.group(0)
        if marcadores is None:
            return f'<sup class="nota-ref">[{rotulo}]</sup>'
        chave = "^" + rotulo
        n = marcadores.get(chave, 0)
        marcadores[chave] = n + 1
        ident = f"nota-ref-{rotulo}" if n == 0 else f"nota-ref-{rotulo}-{n + 1}"
        return f'<sup class="nota-ref" id="{atributo(ident)}">[{rotulo}]</sup>'

    s = RX_NOTA_REF.sub(nota_ref, s)
    s = RX_VERSICULO.sub(lambda m: f'<span class="versiculo">{m.group(1)}</span>', s)
    if RX_ROTULO.fullmatch(txt.strip()):
        s = RX_ROTULO.sub(lambda m: f'<span class="idioma-tag">{m.group(1)}</span>', s)
    s = RX_NEGRITO.sub(lambda m: f"<strong>{m.group(1)}</strong>", s)
    s = RX_ITALICO.sub(lambda m: f"<em>{m.group(1)}</em>", s)
    return _devolver(s.replace(ESCAPE_DE_COLCHETE, ""))

def atributo(valor: str) -> str:
    return html.escape(valor, quote=True)

# ---------------------------------------------------------------- markdown -> corpo HTML
RX_SO_COMENTARIO = re.compile(r"<!--.*?-->", re.S)
RX_MARCA_PAGINA_COLADA = re.compile(r"(?<=\S)<!-- pa:pagina \d+ -->(?=\S)")
RX_MARCA_PAGINA_SOLTA = re.compile(r"\s*<!-- pa:pagina \d+ -->\s*")


def blocos_logicos(md: str) -> list[list[str]]:
    """Agrupa as linhas físicas em blocos lógicos.

    Linha terminada em quebra dura (dois espaços) continua na seguinte; linha em
    branco sempre fecha o bloco. Quase todo bloco tem um segmento só — nesse caso
    o caminho de renderização é exatamente o de antes."""
    blocos: list[list[str]] = []
    atual: list[str] = []
    for linha in md.splitlines():
        if not linha.strip():
            if atual:
                blocos.append(atual)
                atual = []
            continue
        atual.append(linha)
        if not RX_QUEBRA_DURA.search(linha):
            blocos.append(atual)
            atual = []
    if atual:
        blocos.append(atual)
    return blocos


RX_TAG_HTML = re.compile(r"<[^>]+>")
RX_ACENTO_COMBINANTE = re.compile(r"[\u0300-\u036f]")
# A chamada de nota que inline() põe no título (`<sup class="nota-ref">[1IA]</sup>`).
RX_SUP_NOTA = re.compile(r'<sup class="nota-ref"[^>]*>.*?</sup>')


def id_do_titulo(conteudo_html: str, vistos: dict[str, int]) -> str:
    """O endereço de um título SEM âncora própria: `h-<texto>`, o MESMO que o
    app calcula (slugify em src/lib/titulos.ts) — mesma regra, mesma contagem
    de repetidos (h-x, h-x-1, h-x-2). É ele que o "Copiar link desta seção"
    leva, do app e do rolo; sem ele, o link do título saía sem destino e abria
    a obra no começo.

    Conferido contra o app em todo o acervo (2026-10-29). Mexeu numa das duas
    regras, mexa na outra — e rode a conferência de novo.

    Fora da LEI 6 de propósito (o portão não o registra): o endereço muda se o
    título muda, e trancar o texto dos títulos seria caro demais.

    A chamada de nota fica de fora (2026-11-13, decisão do dono): `## Tradução[^6]`
    é `h-traducao`, não `h-traducao-6`. Antes o rolo usava o rótulo da nota e o
    app o número de ordem dela, e os dois discordavam; os ids antigos dos 29
    títulos de então ficaram como apelido (livros/_apelidos/)."""
    texto = html.unescape(RX_TAG_HTML.sub("", RX_SUP_NOTA.sub("", conteudo_html)))
    base = "h-" + re.sub(
        r"^-+|-+$",
        "",
        re.sub(r"[^a-z0-9]+", "-", RX_ACENTO_COMBINANTE.sub("", unicodedata.normalize("NFD", texto.lower()))),
    )
    n = vistos.get(base, 0)
    vistos[base] = n + 1
    return base if n == 0 else f"{base}-{n}"


def corpo_html(md: str, prefixo_id: str = "", lang_doc: str = "") -> tuple[str, int]:
    """Emite uma sequência PLANA de elementos. A hierarquia fica em data-n —
    o motor a reconstrói. Plano no HTML significa que qualquer leitor ingênuo
    (incluindo uma IA) lê o texto na ordem certa, do começo ao fim."""
    saida: list[str] = []
    usados: set[str] = set()
    marcadores: dict[str, int] = {}
    titulos_vistos: dict[str, int] = {}
    n_headings = 0

    # ```verso (D3, 2026-09-29): a citação em verso fica UM bloco, com a quebra
    # de cada linha. Vira quebra dura, que blocos_logicos já sabe juntar com
    # <br>; a sentinela marca o bloco para ganhar a classe "verso" abaixo.
    md = RX_VERSO_BLOCO.sub(
        lambda m: SENTINELA_VERSO + "  \n".join(l for l in m.group(1).split("\n") if l.strip()), md
    )

    def id_unico(bruto: str) -> str:
        # prefixo "anchor-" igual ao do app: o id que o app calcula para um
        # versículo é o id que o rolo tem, sem tradução no meio
        base = "anchor-" + ((prefixo_id + bruto) if prefixo_id else bruto)
        cand, i = base, 2
        while cand in usados:
            cand, i = f"{base}-{i}", i + 1
        usados.add(cand)
        return cand

    for bloco in blocos_logicos(md):
        segmentos = [l.rstrip() for l in bloco]
        # A marca de página do Corretor (`<!-- pa:pagina N -->`) também vem NO
        # MEIO do parágrafo, no ponto exato da virada — até dentro da palavra
        # (`estran<!-- pa:pagina 02 -->geiro`). Sozinha na linha ela já era
        # pulada logo abaixo; no meio, o inline() a escapava e ela saía escrita
        # no texto. O motor do app já a esconde (tortura, caso 52b).
        # Só a linha que TEM a marca é tocada: o resto do acervo sai byte a byte
        # como saía (conferido nos 1158 rolos).
        segmentos = [
            s if "<!-- pa:pagina" not in s or RX_SO_COMENTARIO.fullmatch(s.strip())
            else RX_MARCA_PAGINA_SOLTA.sub(" ", RX_MARCA_PAGINA_COLADA.sub("", s)).strip()
            for s in segmentos
        ]
        crua = segmentos[0]

        # A etiqueta de idioma sai ANTES da âncora de endereço: as duas fecham o
        # bloco e podem estar na mesma linha (`texto ^gn-1-1 ^por`). Retirada
        # nesta ordem, o endereço fica intacto para o RX_ANCORA logo abaixo.
        segmentos[-1], lang_marcado, dir_marcado = etiqueta_idioma(segmentos[-1])
        if len(segmentos) == 1:
            crua = segmentos[0]

        # A âncora fecha o bloco, então vive no último segmento.
        ancora = ""
        m = RX_ANCORA.search(segmentos[-1])
        if m:
            ancora = id_unico(m.group(1))
            segmentos[-1] = segmentos[-1][: m.start()].rstrip()
            if len(segmentos) == 1:
                crua = segmentos[0]

        attr_id = f' id="{atributo(ancora)}"' if ancora else ""

        # comentário HTML na fonte é bilhete do extrator, não texto da obra
        if re.fullmatch(r"<!--.*?-->", crua.strip(), re.S):
            continue

        if re.fullmatch(r"-{3,}|\*{3,}|_{3,}", crua.strip()):
            saida.append('<hr class="regua">')
            continue

        mh = re.match(r"^(#{1,})\s+(.*)$", crua)
        if mh:
            n = len(mh.group(1))
            texto = mh.group(2).strip()
            n_headings += 1
            conteudo = inline(texto, marcadores)
            # O id conta TODO título (como o app), mas só é usado no que não
            # tem âncora — âncora é endereço publicado e não se troca.
            id_titulo = id_do_titulo(conteudo, titulos_vistos)
            if not attr_id:
                attr_id = f' id="{atributo(id_titulo)}"'
            # Título também aceita etiqueta: é justamente onde a detecção falha,
            # porque título costuma ter duas ou três palavras.
            hl, hd = (lang_marcado, dir_marcado) if lang_marcado else idioma_da_linha(texto, lang_doc)
            attr_h = (f' lang="{hl}"' if hl else "") + (' dir="rtl"' if hd == "rtl" else "")
            if n <= 6:
                saida.append(f'<h{n} data-n="{n}" style="--n:{n}"{attr_h}{attr_id}>{conteudo}</h{n}>')
            else:
                saida.append(
                    f'<div role="heading" aria-level="{n}" data-n="{n}" style="--n:{n}"{attr_h}{attr_id}>{conteudo}</div>'
                )
            continue

        classes = ["paragrafo"]
        corpo = crua
        if corpo.startswith(SENTINELA_VERSO):
            classes.append("verso")
            corpo = corpo[len(SENTINELA_VERSO):]
        elif corpo.lstrip().startswith(">"):
            classes.append("citacao")
            corpo = corpo.lstrip()[1:].lstrip()
        elif re.match(r"^\s*[-*+]\s+", corpo):
            classes.append("item")
            corpo = re.sub(r"^\s*[-*+]\s+", "", corpo)
        elif re.match(r"^\s*\d+[.)]\s+", corpo):
            classes.append("item")

        def miolo_de(texto: str) -> str:
            # O rótulo do dispositivo de lei (`**Art. 5º**`, `**§ 1º**`, `**II –**`)
            # só vira tocável no parágrafo que tem âncora e não é citação nem
            # verso — as mesmas condições do motor, que marca o <strong> do
            # parágrafo direto. Sai <strong class="dispositivo">: o negrito do
            # impresso fica, e o rolo_template sabe copiar o link a partir dele.
            if ancora and "citacao" not in classes and "verso" not in classes:
                mr = RX_ROTULO_DISPOSITIVO.match(texto)
                if mr:
                    rotulo = html.escape(mr.group(1), quote=False)
                    return f'<strong class="dispositivo">{rotulo}</strong>' + inline(texto[mr.end():], marcadores)
            return inline(texto, marcadores)

        if len(segmentos) > 1:
            # Bloco ligado por quebra dura: UM parágrafo, <br> entre as linhas.
            # O primeiro segmento já perdeu o prefixo de citação/lista acima.
            partes = [corpo] + segmentos[1:]
            # Etiqueta escrita vence detecção: o que o autor declarou não se discute.
            lang, direcao = (lang_marcado, dir_marcado) if lang_marcado else idioma_da_linha(" ".join(partes), lang_doc)
            attr_lang = f' lang="{lang}"' if lang else ""
            attr_dir = ' dir="rtl"' if direcao == "rtl" else ""
            miolo = "<br>".join(
                (miolo_de(p) if k == 0 else inline(p, marcadores)) for k, p in enumerate(partes) if p
            )
            saida.append(
                f'<p class="{" ".join(classes)}"{attr_lang}{attr_dir}{attr_id}>{miolo}</p>'
            )
            continue

        lang, direcao = (lang_marcado, dir_marcado) if lang_marcado else idioma_da_linha(corpo, lang_doc)
        attr_lang = f' lang="{lang}"' if lang else ""
        attr_dir = ' dir="rtl"' if direcao == "rtl" else ""
        saida.append(
            f'<p class="{" ".join(classes)}"{attr_lang}{attr_dir}{attr_id}>{miolo_de(corpo)}</p>'
        )

    return "\n".join(saida), n_headings

# ---------------------------------------------------------------- ficha e meta tags
ROTULOS = [
    ("author", "Autor"),
    ("translator", "Tradutor"),
    ("translation", "Tradutor"),              # nome antigo; sai na migração (Saneamento)
    ("editor", "Editor"),
    ("base_edition", "Edição de base"),
    ("dk", "Diels-Kranz (5ª ed. em diante)"),
    ("language", "Idioma"),
    # TRECHOS NOUTRA LINGUA. Um livro pode estar quase todo numa lingua e
    # trazer capitulos inteiros noutra: Daniel 2:4b-7:28 e Esdras 4:8-6:18 e
    # 7:12-26 sao ARAMAICO dentro da Biblia Hebraica. O campo `language` diz a
    # lingua da obra; este diz onde ela deixa de valer. Formato: o codigo
    # primeiro (maquina), a referencia depois (gente).
    ("language_also", "Trechos noutra língua"),
    ("year_original", "Ano do original"),
    ("publisher", "Editora"),
    ("reference_system", "Sistema de referência"),
    ("sistema_referencia", "Sistema de referência"),   # nome antigo
    ("text_version", "Versão do texto"),       # texto jurídico: original | compiled (N84)
    ("accessed", "Consultado em"),             # data ISO da consulta à fonte (N84)
    ("abbrev", "Abreviatura"),
    ("abrev", "Abreviatura"),                 # nome antigo
    ("urn", "URN"),
    ("license", "Licença"),
    ("source", "Fonte"),
]

def versao_do_acervo() -> str:
    """A versão do acervo é a do CITATION.cff na raiz do repositório — o mesmo
    arquivo que o GitHub e o Zenodo leem. Uma fonte só para o número."""
    cff = Path(__file__).resolve().parents[2] / "CITATION.cff"
    if cff.exists():
        m = re.search(r'^version:\s*"?([\w.\-]+)', cff.read_text(encoding="utf-8"), re.M)
        if m:
            return m.group(1)
    return ""


VERSAO_ACERVO = versao_do_acervo()


def doi_do_acervo() -> str:
    """O DOI de conceito do acervo (todas as versões), do mesmo CITATION.cff."""
    cff = Path(__file__).resolve().parents[2] / "CITATION.cff"
    if cff.exists():
        m = re.search(r'^doi:\s*"?([^"\s]+)', cff.read_text(encoding="utf-8"), re.M)
        if m:
            return m.group(1)
    return ""


DOI_ACERVO = doi_do_acervo()


def _nomes(v) -> str:
    return "; ".join(map(str, v)) if isinstance(v, list) else str(v or "")


def como_citar(meta: dict, slug: str, site: str) -> tuple[str, str]:
    """(citação em texto, BibTeX) de uma obra. Fase 6: autor, obra, tradutor ou
    editor, Pedra Angular com a versão do acervo, URN, endereço e data de acesso
    — que só quem cita sabe, por isso fica marcada. Espelho no app:
    src/lib/citacao.ts (ficha Detalhes). Mexeu num, mexa no outro."""
    autor, titulo = _nomes(meta.get("author")), str(meta.get("title") or slug)
    url = f"{site}/rolo/{slug}.html"
    resp = []
    if meta.get("translator"):
        resp.append(f"Tradução de {_nomes(meta['translator'])}")
    # cite_in: a obra maior (ABNT) já traz o editor dentro; vence o «Edição de».
    # Sem ela a citação perde a edição ao sair da página (Διαφορεύς, 2026-11-02).
    if meta.get("cite_in"):
        resp.append(f"In: {str(meta['cite_in']).rstrip('. ')}")
    elif meta.get("editor"):
        resp.append(f"Edição de {_nomes(meta['editor'])}")
    versao = f", versão {VERSAO_ACERVO}" if VERSAO_ACERVO else ""
    partes = [f"{autor.upper()}. " if autor else "", f"{titulo}. ",
              "".join(r + ". " for r in resp),
              f"Pedra Angular (org. Διαφορεύς){versao}. ",
              f"DOI: {DOI_ACERVO}. " if DOI_ACERVO else "",
              f"URN: {meta['urn']}. " if meta.get("urn") else "",
              f"Disponível em: {url}. Acesso em: [data do acesso]."]
    texto = "".join(partes)
    campos = [("author", autor), ("title", titulo),
              ("note", "; ".join(resp + ([f"URN {meta['urn']}"] if meta.get("urn") else []))),
              ("howpublished", f"Pedra Angular (org. Διαφορεύς){versao}"),
              ("doi", DOI_ACERVO), ("url", url), ("urldate", "")]
    bib = f"@misc{{pa-{slug},\n" + ",\n".join(f"  {k} = {{{v}}}" for k, v in campos if v or k == "urldate") + "\n}"
    return texto, bib


def ficha_html(meta: dict, slug: str, md_href: str, site: str = "https://pedraangular.app.br") -> str:
    itens = []
    for chave, rotulo in ROTULOS:
        v = meta.get(chave)
        if not v:
            continue
        itens.append(f"        <dt>{rotulo}</dt><dd>{html.escape(str(v))}</dd>")
    itens.append(f"        <dt>Identificador</dt><dd>{html.escape(slug)}</dd>")
    itens.append(
        f'        <dt>Markdown</dt><dd><a href="{atributo(md_href)}">{html.escape(md_href)}</a></dd>'
    )
    if meta.get("urn"):
        pelo_urn = f"{site}/urn/?{meta['urn']}"
        itens.append(f'        <dt>Endereço por URN</dt><dd style="overflow-wrap:anywhere"><a href="{atributo(pelo_urn)}">{html.escape(pelo_urn)}</a>'
                     f' <span class=n>(uma passagem: acrescente <code>:216a</code>, <code>:1.1</code>…)</span></dd>')
    if meta.get("dk"):
        dk = str(meta["dk"])
        pelo_dk = f"{site}/urn/?DK%20{dk.replace(' ', '%20')}"
        itens.append(f'        <dt>Endereço por Diels-Kranz</dt><dd style="overflow-wrap:anywhere"><a href="{atributo(pelo_dk)}">'
                     f'{html.escape(site)}/urn/?DK {html.escape(dk)}</a>'
                     f' <span class=n>(um fragmento: acrescente o número, <code>DK {html.escape(dk)} 12</code>)</span></dd>')
    texto, bib = como_citar(meta, slug, site)
    # endereço e BibTeX são compridos: quebram na tela do celular, sem rolagem lateral
    quebra = "overflow-wrap:anywhere"
    itens.append(f'        <dt>Como citar</dt><dd id="como-citar" style="{quebra}">{html.escape(texto)}'
                 f'<details><summary>BibTeX (Zotero, LaTeX)</summary>'
                 f'<pre style="white-space:pre-wrap;{quebra}">{html.escape(bib)}</pre></details></dd>')
    return "\n".join(itens)

def meta_tags(meta: dict) -> str:
    saida = []
    mapa = {
        "author": "author",
        "translator": "tradutor",
        "editor": "editor",
        "language": "idioma",
        "license": "licenca",
        "source": "fonte",
        "publisher": "editora",
        "year_original": "ano_original",
        "sistema_referencia": "sistema_referencia",
    }
    for chave, nome in mapa.items():
        v = meta.get(chave)
        if v:
            saida.append(f'<meta name="{nome}" content="{atributo(str(v))}">')
    # as etiquetas que o Zotero e o Google Acadêmico leem sozinhos (Fase 6)
    if meta.get("title"):
        saida.append(f'<meta name="citation_title" content="{atributo(str(meta["title"]))}">')
    autores = meta.get("author") or []
    for a in (autores if isinstance(autores, list) else [autores]):
        saida.append(f'<meta name="citation_author" content="{atributo(str(a))}">')
    saida.append('<meta name="citation_publisher" content="Pedra Angular">')
    if meta.get("urn"):
        saida.append(f'<meta name="DC.identifier" content="{atributo(str(meta["urn"]))}">')
    saida.append('<meta name="generator" content="gerador_rolo.py — Pedra Angular">')
    return "\n".join(saida)

# ---------------------------------------------------------------- montagem do arquivo
# A Cardo entra como SUPLEMENTO, restrita ao grego e ao hebraico: a Atkinson
# tem 4 dos 144 caracteres do bloco grego, então o Novo Testamento inteiro saía
# desenhado por uma fonte do aparelho — diferente no Windows, no Android e no
# iPhone, e diferente do que o app-leitura mostra. É a mesma montagem do app
# (NORMAS.md N70 e N72): mesma família não, mas mesmo mecanismo — o navegador
# escolhe por caractere, e o arquivo só é baixado se aparecer grego ou hebraico.
FAIXA_SUPLEMENTO = "U+0370-03FF,U+1F00-1FFF,U+0590-05FF,U+FB1D-FB4F"

def css_fonte_local(rel: str = "fontes") -> str:
    return (
        f"  @font-face{{font-family:'Atkinson Hyperlegible';font-weight:400;font-style:normal;font-display:swap;\n"
        f"    src:url({rel}/Atkinson-Regular.woff2) format('woff2');}}\n"
        f"  @font-face{{font-family:'Atkinson Hyperlegible';font-weight:700;font-style:normal;font-display:swap;\n"
        f"    src:url({rel}/Atkinson-Bold.woff2) format('woff2');}}\n"
        f"  @font-face{{font-family:'Cardo';font-weight:400;font-style:normal;font-display:swap;\n"
        f"    src:url({rel}/Cardo-Regular.woff2) format('woff2');\n"
        f"    unicode-range:{FAIXA_SUPLEMENTO};}}"
    )

def css_fonte_embutida(dir_fontes: Path) -> str:
    def b64(nome: str) -> str:
        return base64.b64encode((dir_fontes / nome).read_bytes()).decode("ascii")
    return (
        f"  @font-face{{font-family:'Atkinson Hyperlegible';font-weight:400;font-style:normal;font-display:swap;\n"
        f"    src:url(data:font/woff2;base64,{b64('Atkinson-Regular.woff2')}) format('woff2');}}\n"
        f"  @font-face{{font-family:'Atkinson Hyperlegible';font-weight:700;font-style:normal;font-display:swap;\n"
        f"    src:url(data:font/woff2;base64,{b64('Atkinson-Bold.woff2')}) format('woff2');}}\n"
        f"  @font-face{{font-family:'Cardo';font-weight:400;font-style:normal;font-display:swap;\n"
        f"    src:url(data:font/woff2;base64,{b64('Cardo-Regular.woff2')}) format('woff2');\n"
        f"    unicode-range:{FAIXA_SUPLEMENTO};}}"
    )

def preencher(template: str, campos: dict) -> str:
    fora = template
    for chave, valor in campos.items():
        fora = fora.replace("{{" + chave + "}}", valor)
    return fora

# ---------------------------------------------------------------- partes (2026-09-29)
# Uma obra longa também sai em partes, AO LADO da página inteira: 448 das 1.116
# páginas de obra passavam de 80 KB de texto, e uma ferramenta de leitura de IA
# corta antes disso — a âncora de Mateus 23:23 ficava depois do corte.
#
# O nome de cada parte é CANÔNICO, não posicional: o número do título
# ("Capítulo 23" → 23; Livro 1 › Capítulo 4 → 1.4) ou, sem título, a página
# canônica dos marcadores (Stephanus 327). Publicado, é eterno (LEI 6): o
# portão registra os nomes (parte:23) como registra as âncoras.
LIMITE_PARTE = 80 * 1024
RX_EL_TITULO = re.compile(r'^<(?:h(\d)|div role="heading" aria-level="(\d+)")')
RX_TAGS = re.compile(r"<[^>]+>")
RX_PAGINA_MARCADOR = re.compile(r'id="marker-(\d+)(?:[a-z]\d*)?"')     # 327a e 142 → página
RX_DEF_NOTA = re.compile(r'^<p class="paragrafo[^"]*"[^>]*><sup class="nota-ref" id="([^"]+)">\[([^\]]+)\]</sup>:')
ROMANOS = {"I": 1, "V": 5, "X": 10, "L": 50, "C": 100}


def _romano(tok: str) -> int:
    if not tok or any(c not in ROMANOS for c in tok):
        return 0
    total = 0
    for i, c in enumerate(tok):
        v = ROMANOS[c]
        total += -v if i + 1 < len(tok) and ROMANOS[tok[i + 1]] > v else v
    return total


def _slug_titulo(el: str) -> str:
    t = unicodedata.normalize("NFKD", html.unescape(RX_TAGS.sub(" ", el)))
    t = "".join(c for c in t if not unicodedata.combining(c)).lower()
    return re.sub(r"[^a-z0-9]+", "-", t).strip("-")[:40]


def texto_kb(els: list[str]) -> int:
    return len(re.sub(r"\s+", " ", html.unescape(RX_TAGS.sub(" ", "\n".join(els)))).encode("utf-8"))


RX_SPAN_APELIDO = re.compile(r'<span id="[^"]*" class="apelido"></span>')


def _sem_apelido(el: str) -> str:
    """A divisão em partes olha o elemento SEM os apelidos: o portão calcula as
    partes sem eles, e um apelido colado na definição de nota ([^1]: …) a
    escondia — o gerador e o portão davam nomes diferentes (13 em 19.028)."""
    return RX_SPAN_APELIDO.sub("", el)


def _nivel(el: str) -> int:
    m = RX_EL_TITULO.match(_sem_apelido(el))
    return int(m.group(1) or m.group(2)) if m else 0


def _numero(el: str) -> str:
    """O número do título: algarismo ("Capítulo 23") ou romano ("Livro I")."""
    texto = html.unescape(RX_TAGS.sub(" ", el))
    m = re.search(r"\d+", texto)
    if m:
        return m.group(0)
    for tok in re.findall(r"\b[IVXLC]+\b", texto):
        if _romano(tok):
            return str(_romano(tok))
    return ""


def _junta(prefixo: str, n: str) -> str:
    return f"{prefixo}.{n}" if prefixo else n


def dividir_em_partes(els: list[str], prefixo: str = "") -> list[tuple[str, list[str]]]:
    """[(nome, elementos)]. Corta no primeiro nível de título numerado; parte
    que ainda passe do limite desce ao nível seguinte; sem título, pela página
    canônica dos marcadores. O que vem antes do primeiro corte (o título da
    obra, uma introdução) fica com a primeira parte."""
    if texto_kb(els) <= LIMITE_PARTE:
        return [(prefixo, els)]
    for nv in sorted({_nivel(e) for e in els[1:]} - {0}):
        cortes = [i for i, e in enumerate(els) if i > 0 and _nivel(e) == nv and _numero(e)]
        if len(cortes) < 2:
            continue
        partes = []
        for k, i in enumerate(cortes):
            ini = 0 if k == 0 else i
            fim = cortes[k + 1] if k + 1 < len(cortes) else len(els)
            partes += dividir_em_partes(els[ini:fim], _junta(prefixo, _numero(els[i])))
        return partes
    # títulos sem número (Zaratustra, Dicionário Filosófico): o nome sai do
    # próprio título — estável enquanto o título não mudar
    for nv in sorted({_nivel(e) for e in els[1:]} - {0}):
        cortes = [i for i, e in enumerate(els) if i > 0 and _nivel(e) == nv and _slug_titulo(e)]
        if len(cortes) < 2:
            continue
        partes = []
        for k, i in enumerate(cortes):
            ini = 0 if k == 0 else i
            fim = cortes[k + 1] if k + 1 < len(cortes) else len(els)
            partes += dividir_em_partes(els[ini:fim], _junta(prefixo, _slug_titulo(els[i])))
        return partes
    # sem título nenhum: a página canônica (Stephanus/Bekker 327a → 327)
    grupos: list[tuple[str, list[str]]] = []
    for e in els:
        m = RX_PAGINA_MARCADOR.search(_sem_apelido(e))
        if m and (not grupos or grupos[-1][0] != m.group(1)):
            grupos.append((m.group(1), [e]))
        elif grupos:
            grupos[-1][1].append(e)
        else:
            grupos.append(("", [e]))
    paginas = [g for g in grupos if g[0]]
    if len(paginas) < 2:
        return [(prefixo, els)]                    # indivisível: vai no relatório
    if not grupos[0][0] and len(grupos) > 1:       # preâmbulo junto da 1ª página
        grupos[1] = (grupos[1][0], grupos[0][1] + grupos[1][1])
        grupos = grupos[1:]
    return [(_junta(prefixo, pg), g) for pg, g in grupos]


def partes_da_obra(corpo: str) -> list[tuple[str, list[str]]]:
    """[] se a obra cabe numa leitura; senão as partes, com nomes únicos."""
    els = [l for l in corpo.split("\n") if l.strip()]
    if texto_kb(els) <= LIMITE_PARTE:
        return []
    # As definições das notas ([^n]: …) ficam no fim do arquivo; juntas, só na
    # República são 2.826. Saem do texto e formam partes próprias, notas-<n>.
    texto = [e for e in els if not RX_DEF_NOTA.match(_sem_apelido(e))]
    defs = [e for e in els if RX_DEF_NOTA.match(_sem_apelido(e))]
    blocos: list[tuple[str, list[str]]] = []
    for e in defs:
        if not blocos or texto_kb(blocos[-1][1] + [e]) > LIMITE_PARTE:
            blocos.append((f"notas-{RX_DEF_NOTA.match(_sem_apelido(e)).group(2)}", []))
        blocos[-1][1].append(e)
    partes, vistos = [], Counter()
    for nome, grupo in dividir_em_partes(texto) + blocos:
        nome = nome or "0"
        vistos[nome] += 1
        partes.append((nome if vistos[nome] == 1 else f"{nome}-{vistos[nome]}", grupo))
    return partes


def com_apelidos(corpo: str, raiz_corpus: Path, slug: str) -> str:
    """LEI 6. Um id publicado que saiu do texto (o [216] de página, o marker-1
    falso das notas) continua existindo: um <span> vazio com o id antigo,
    imediatamente antes do elemento que marca o mesmo ponto hoje (no título,
    logo depois da tag de abertura: veja inserir). A tabela
    mora em livros/_apelidos/<id>.json e é lida também pelo app e pelo portão."""
    arq = raiz_corpus / "_apelidos" / f"{slug}.json"
    if not arq.exists():
        return corpo
    mapa = json.loads(arq.read_text(encoding="utf-8"))
    por_alvo: dict[str, list[str]] = {}
    for antigo, novo in mapa.items():
        if antigo.startswith("parte:"):       # parte não é id de elemento: vira página (paginas_de_parte_antiga)
            continue
        por_alvo.setdefault(novo, []).append(antigo)

    def inserir(m: "re.Match[str]") -> str:
        antigos = por_alvo.get(m.group(2), [])
        spans = "".join(f'<span id="{atributo(a)}" class="apelido"></span>' for a in antigos)
        # Título: o apelido vai DENTRO, logo depois da tag de abertura. Antes
        # dela, viraria a última linha da seção ANTERIOR (o rolo agrupa por
        # data-n), e o link antigo abriria a seção errada. Dentro, o
        # irParaAncora do rolo_template acha o título e abre a seção dele.
        if re.fullmatch(r"h\d", m.group(1)) or 'role="heading"' in m.group(0):
            return m.group(0) + spans
        return spans + m.group(0)

    novo_corpo = re.sub(r'<(\w+)[^>]*?\sid="([^"]+)"[^>]*>', inserir, corpo)
    faltam = set(por_alvo) - set(re.findall(r'\sid="([^"]+)"', corpo))
    if faltam:
        print(f"  ! {slug}: apelido aponta para id que não existe: {sorted(faltam)[:3]}", file=sys.stderr)
    return novo_corpo


def _rotulo_parte(nome: str, els: list[str]) -> str:
    if nome.startswith("notas-"):
        return f"Notas, a partir da {nome[6:]}"
    titulo = next((e for e in els if _nivel(e)), "")
    texto = re.sub(r"\s+", " ", html.unescape(RX_TAGS.sub(" ", titulo))).strip()
    return texto or f"Parte {nome}"


CSS_PARTES = """
/* só o que o texto de uma parte usa; a casca vem de casca_css */
.paragrafo{margin:0 0 .9em}
.marcador,.versiculo{font-family:var(--mono,monospace);font-size:.74em;opacity:.85;white-space:nowrap}
.nota-ref{font-size:.7em}
.paragrafo.verso{margin-left:2.4rem}
.paragrafo.citacao{border-left:3px solid currentColor;margin-left:1.2rem;padding-left:1rem;font-style:italic}
.nav-partes{font-family:var(--ui-fonte,sans-serif);font-size:.85em}
"""


def escrever_casca_compartilhada(saida: Path) -> None:
    """casca.css e casca.js, uma vez só, na raiz do rolo: as 19 mil páginas de
    parte os leem (mesma origem, LEI 3) em vez de repetir 7 KB cada uma."""
    css = re.sub(r"^\s*<style>|</style>\s*$", "", casca_css("").strip())
    (saida / "casca.css").write_text(css + CSS_PARTES, encoding="utf-8")
    js = re.sub(r"^\s*<script>|</script>\s*$", "", CASCA_JS.strip())
    (saida / "casca.js").write_text(js, encoding="utf-8")


def cabeca_busca(descricao: str = "", canonico: str = "") -> str:
    """O que o buscador lê para escolher e mostrar a página: a descrição (o
    trecho sob o título no Google) e o endereço canônico (qual das cópias de um
    mesmo endereço conta). Vazio quando não há o que dizer."""
    linhas = []
    if descricao:
        linhas.append(f'<meta name="description" content="{atributo(descricao)}">')
    if canonico:
        linhas.append(f'<link rel="canonical" href="{atributo(canonico)}">')
    return "\n".join(linhas)


def cabeca_leve(titulo: str, lang: str, prefixo: str = "../", descricao: str = "",
                canonico: str = "", app: str = "") -> list[str]:
    """A casca de cabeca(), com CSS e JS em arquivo compartilhado."""
    return [
        f"<!DOCTYPE html><html lang={lang or 'pt-BR'} data-theme=noite><head><meta charset=UTF-8>",
        '<meta name="viewport" content="width=device-width, initial-scale=1.0">',
        f"<title>{html.escape(titulo)} · Pedra Angular</title>",
        cabeca_busca(descricao, canonico),
        f'<link rel="stylesheet" href="{prefixo}casca.css"><script src="{prefixo}casca.js"></script>',
        "</head><body>",
        '<a class=pular href="#conteudo">Pular para o conteúdo</a>',
        barra_angular(prefixo, app),
        '<nav id="ui-sumario" class="sumario" hidden aria-label="Sumário desta página"></nav>',
        aviso_rolo(app),
        '<div class=w id=conteudo>',
    ]


def escrever_partes(partes, slug: str, titulo: str, meta: dict, md_href: str, lang_html: str,
                    template: str, saida: Path, css_fonte: str, site: str) -> list[tuple[str, int]]:
    """As páginas /rolo/<id>/<parte>.html e o índice /rolo/<id>/index.html.
    Devolve as partes que ainda passam do limite (para o relatório)."""
    pasta = saida / slug
    pasta.mkdir(parents=True, exist_ok=True)
    base = f"{site}/rolo/{slug}"
    grandes = []
    autor_txt = _autores(meta.get("author"))
    titulo_obra, _, idioma = textos_de_busca(meta, titulo, autor_txt, lang_html)
    for k, (nome, els) in enumerate(partes):
        rotulo = _rotulo_parte(nome, els)
        nav = [f'<a href="index.html">todas as partes</a>', f'<a href="../{slug}.html">a obra inteira</a>']
        if k > 0:
            nav.insert(0, f'<a href="{atributo(partes[k - 1][0])}.html">← anterior</a>')
        if k + 1 < len(partes):
            nav.append(f'<a href="{atributo(partes[k + 1][0])}.html">próxima →</a>')
        barra = f'<p class="paragrafo nav-partes">{" · ".join(nav)}</p>'
        endereco = f'<p class="paragrafo nav-partes">Esta parte: {html.escape(base)}/{html.escape(nome)}.html</p>'
        autor = autor_txt
        # "Leviathan, CAPVT X — Thomas Hobbes (latim, 1668)": o capítulo e a obra
        # no título; a descrição diz onde a parte fica e que o resto está ao lado.
        desc_parte = (f"{rotulo}, de {titulo}" + (f", de {autor}" if autor and autor.lower() not in titulo.lower() else "")
                      + (f", em {idioma}" if idioma else "")
                      + f". Parte {k + 1} de {len(partes)}; a obra inteira e as outras partes estão "
                      "no Pedra Angular, de graça e sem cadastro.")
        pagina = cabeca_leve(f"{rotulo} · {titulo_obra}", lang_html,
                             descricao=desc_parte, canonico=f"{base}/{nome}.html",
                             app=href_app(slug, site)) + [
            f"<h1>{html.escape(titulo)}</h1>",
            f"<p class=n>{html.escape(autor)}{' · ' if autor else ''}{html.escape(rotulo)}</p>",
            barra, endereco,
            f'<article id="texto" lang="{atributo(lang_html)}">', *els, "</article>",
            barra, "</div></body></html>",
        ]
        (pasta / f"{nome}.html").write_text("\n".join(pagina), encoding="utf-8")
        if texto_kb(els) > LIMITE_PARTE:
            grandes.append((nome, texto_kb(els) // 1024))

    linhas = cabeca(f"{titulo_obra} — partes", "../",
                    descricao=f"Índice das {len(partes)} partes de {titulo}"
                    + (f", de {autor_txt}" if autor_txt else "") + (f", em {idioma}" if idioma else "")
                    + ": uma página por capítulo, livro ou seção.",
                    canonico=f"{base}/index.html", app=href_app(slug, site))
    linhas.append(f"<h1>{html.escape(titulo)} — partes</h1>")
    linhas.append(
        f"<p>A obra inteira está em <a href=\"../{atributo(slug)}.html\">{html.escape(base)}.html</a>. "
        f"Aqui ela vem em {len(partes)} partes, uma por capítulo, livro ou seção, cada uma "
        "cabendo numa leitura. As âncoras são as mesmas da obra inteira: "
        f"<code>{html.escape(base)}/&lt;parte&gt;.html#anchor-…</code>.</p><ul>"
    )
    for nome, els in partes:
        linhas.append(
            f'<li><a href="{atributo(nome)}.html">{html.escape(base)}/{html.escape(nome)}.html</a>'
            f' <span class=n>— {html.escape(_rotulo_parte(nome, els))} · {texto_kb(els) // 1024} KB</span></li>'
        )
    linhas.append("</ul>\n</div></body></html>")
    (pasta / "index.html").write_text("\n".join(linhas), encoding="utf-8")
    return grandes


def paginas_de_parte_antiga(partes, slug: str, titulo: str, raiz_corpus: Path, saida: Path) -> int:
    """LEI 6 para as partes. Uma obra achatada que ganha estrutura muda de
    partes: a /rolo/<id>/0.html publicada deixa de existir. O apelido
    `"parte:0": "<id>"` (livros/_apelidos/<id>.json) diz onde aquele trecho
    começa hoje; aqui a página antiga vira um aviso que leva até lá — escrito no
    corpo, para quem não segue o refresh. O portão aceita o apelido como aceita
    o de âncora: o alvo tem de existir (2026-09-30)."""
    arq = raiz_corpus / "_apelidos" / f"{slug}.json"
    if not arq.exists():
        return 0
    antigas = {k[6:]: v for k, v in json.loads(arq.read_text(encoding="utf-8")).items() if k.startswith("parte:")}
    atuais = {nome for nome, _ in partes}
    escritas = 0
    for nome, alvo in antigas.items():
        if nome in atuais:
            continue
        dono = next((n for n, els in partes if any(f'id="{alvo}"' in e for e in els)), None)
        href = f"{dono}.html#{alvo}" if dono else f"../{slug}.html#{alvo}"
        linhas = cabeca(titulo, "../", extra_head=(
            f'<link rel="canonical" href="{atributo(href)}">'
            f'<meta http-equiv="refresh" content="3; url={atributo(href)}">'
            '<meta name="robots" content="noindex">'))
        linhas += [
            "<h1>Endereço antigo</h1>",
            f"<p>Esta parte de <em>{html.escape(titulo)}</em> mudou de nome quando a obra ganhou a "
            f'estrutura da edição. O mesmo trecho está em <a href="{atributo(href)}">{html.escape(href)}</a>.</p>',
            f'<p><a href="{atributo(href)}">Ir para o texto →</a></p>',
            "</div></body></html>",
        ]
        pasta = saida / slug
        pasta.mkdir(parents=True, exist_ok=True)
        (pasta / f"{nome}.html").write_text("\n".join(linhas), encoding="utf-8")
        escritas += 1
    return escritas


def _ano(meta: dict) -> str:
    """O ano para o título: 1668, "380 a.C."; texto comprido ou estranho, nada."""
    v = meta.get("year_original")
    if v is None or v == "":
        return ""
    if isinstance(v, int):
        return f"{-v} a.C." if v < 0 else str(v)
    v = str(v).strip()
    return v if len(v) <= 14 else ""


def _autores(v) -> str:
    if isinstance(v, list):
        v = ", ".join(str(x) for x in v if x)
    v = str(v or "").strip()
    return "" if v in ("—", "-", "null", "None") else v


def textos_de_busca(meta: dict, titulo: str, autor: str, lang_html: str) -> tuple[str, str, str]:
    """(título da aba, descrição, «em que língua») de uma obra, para o buscador.

    O <title> é o que o Google mostra em azul e pesa mais que tudo no que a
    página "é". Só "Leviathan · Pedra Angular" não dizia nem o autor nem a
    língua — e quem procura escreve "Hobbes latim" (Διαφορεύς, 2026-12-14).
    Agora: "Leviathan — Thomas Hobbes (latim, 1668)". A descrição é a frase
    sob o título no resultado: diz o que há, numa língua que se lê."""
    autor = _autores(autor)
    idioma = NOME_IDIOMA.get(lang_html, "")
    ano = _ano(meta)
    entre = ", ".join(x for x in (idioma, ano) if x)
    titulo_pagina = titulo
    if autor and autor.lower() not in titulo.lower():
        titulo_pagina += f" — {autor}"
    if entre and titulo_pagina.endswith(")"):
        # "Mateus (Novo Testamento Grego, SBLGNT)": um parêntese só
        titulo_pagina = titulo_pagina[:-1] + f"; {entre})"
    elif entre:
        titulo_pagina += f" ({entre})"
    frase = titulo + (f", de {autor}" if autor and autor.lower() not in titulo.lower() else "")
    if idioma:
        frase += f", em {idioma}"
    if ano:
        frase += f" ({ano})"
    trad = _autores(meta.get("translator"))
    if trad:
        frase += f", tradução de {trad}"
    descricao = (f"{frase}. Texto integral, gratuito e sem cadastro, com as referências "
                 "canônicas e como citar. Pedra Angular, biblioteca de textos-fonte.")
    return titulo_pagina, descricao, idioma


def json_ld_obra(meta: dict, titulo: str, autor: str, lang_html: str, url: str,
                 descricao: str, site: str) -> str:
    """Dados estruturados (schema.org) da obra: dizem ao Google, sem adivinhar,
    que a página é um livro, de quem, em que língua, de graça e sob que
    licença."""
    dados: dict = {
        "@context": "https://schema.org",
        "@type": "Book",
        "name": titulo,
        "url": url,
        "description": descricao,
        "isAccessibleForFree": True,
        "publisher": {"@type": "Organization", "name": "Pedra Angular", "url": site + "/"},
        "isPartOf": {"@type": "WebSite", "name": "Pedra Angular", "url": site + "/"},
    }
    if lang_html:
        dados["inLanguage"] = lang_html
    if meta.get("original_title") and str(meta["original_title"]) != titulo:
        dados["alternateName"] = str(meta["original_title"])
    autores = meta.get("author") or autor
    autores = [a for a in (autores if isinstance(autores, list) else [autores]) if _autores(a)]
    if autores:
        dados["author"] = [{"@type": "Person", "name": str(a)} for a in autores]
    if _autores(meta.get("translator")):
        trads = meta["translator"]
        dados["translator"] = [{"@type": "Person", "name": str(t)}
                               for t in (trads if isinstance(trads, list) else [trads])]
    ano = meta.get("year_original")
    if isinstance(ano, int) and ano > 0:
        dados["dateCreated"] = str(ano)
    if meta.get("urn"):
        dados["identifier"] = str(meta["urn"])
    lic = str(meta.get("license") or "")
    m = re.match(r"CC-(BY(?:-SA|-NC|-ND)*)-(\d\.\d)$", lic, re.I)
    if m:
        dados["license"] = f"https://creativecommons.org/licenses/{m[1].lower()}/{m[2]}/"
    elif lic.upper() in ("PUBLIC-DOMAIN", "PD", "CC0", "CC0-1.0"):
        dados["license"] = "https://creativecommons.org/publicdomain/zero/1.0/" if "CC0" in lic.upper() \
            else "https://creativecommons.org/publicdomain/mark/1.0/"
    corpo = json.dumps(dados, ensure_ascii=False).replace("</", "<\\/")
    return f'<script type="application/ld+json">{corpo}</script>'


def lang_do_documento(meta: dict) -> str:
    """BCP 47 do `language:` da obra, sem relatar desconhecido (isso é papel
    do idioma_bcp47, que conta cada obra uma vez só)."""
    bruto = meta.get("language")
    if isinstance(bruto, list):
        bruto = bruto[0] if bruto else ""
    return IDIOMAS_BCP47.get(_idioma_primario(str(bruto or "")), "")


def corpo_da_obra(md: str, meta: dict, raiz_corpus: Path, slug: str) -> tuple[str, int]:
    """O corpo HTML exatamente como vai ao ar — com colofão e apelidos. O
    portão (scripts/acervo/portao_acervo.py) usa esta mesma função para saber
    que partes existem: dois cálculos do mesmo fato divergem."""
    corpo, n_head = corpo_html(md, lang_doc=lang_do_documento(meta))
    # Colofão (D23): a assinatura da edição mora no front matter e sai no fim,
    # com o risco vertical da citação — nunca escrita no texto com ">".
    if meta.get("colophon"):
        corpo += f'\n<p class="paragrafo citacao colofao-obra">{inline(meta["colophon"])}</p>'
    return com_apelidos(corpo, raiz_corpus, slug), n_head


def gerar_obra(entrada: dict, raiz_corpus: Path, template: str, saida: Path, css_fonte: str,
               gemeo_md: bool = True, site: str = "https://pedraangular.app.br") -> dict | None:
    caminho = raiz_corpus / entrada["arquivo"]
    if not caminho.exists():
        print(f"  ! ausente: {entrada['arquivo']}", file=sys.stderr)
        return None
    bruto = caminho.read_text(encoding="utf-8")
    meta, md = separar_yaml(bruto)
    slug = entrada.get("id") or caminho.stem
    titulo = meta.get("title") or entrada.get("titulo") or slug
    autor = meta.get("author") or entrada.get("autor") or ""
    if autor in ("—", "-", "null"):
        autor = meta.get("translator", "")
    corpo, n_head = corpo_da_obra(md, meta, raiz_corpus, slug)
    lang_html = idioma_bcp47(meta.get("language"))
    titulo_pagina, descricao, _ = textos_de_busca(meta, titulo, autor, lang_html)
    url_obra = f"{site}/rolo/{slug}.html"
    busca = "\n".join([
        f'<link rel="canonical" href="{atributo(url_obra)}">',
        '<meta property="og:type" content="book">',
        '<meta property="og:site_name" content="Pedra Angular">',
        f'<meta property="og:title" content="{atributo(titulo_pagina)}">',
        f'<meta property="og:description" content="{atributo(descricao)}">',
        f'<meta property="og:url" content="{atributo(url_obra)}">',
        json_ld_obra(meta, titulo, autor, lang_html, url_obra, descricao, site),
    ])
    # Publicado ao lado do app, o .md já está servido em /livros/ — copiá-lo para
    # /rolo/ seria duplicar o corpus inteiro no site sem ganhar nada. Solto (num
    # pendrive, numa pasta), o gêmeo é a única forma de ter a fonte por perto.
    md_href = f"{slug}.md" if gemeo_md else f"../livros/{entrada['arquivo']}"

    # Obra longa: partes ao lado (ver partes_da_obra). A página inteira fica, e
    # ganha no topo o endereço do índice das partes, por extenso.
    partes = partes_da_obra(corpo)
    grandes = []
    if partes:
        grandes = escrever_partes(partes, slug, titulo, meta, md_href, lang_html,
                                  template, saida, css_fonte, site)
        corpo = (f'<p class="paragrafo nav-partes">Obra longa: também em {len(partes)} partes, uma por '
                 f'capítulo, livro ou seção, cada uma cabendo numa leitura — '
                 f'<a href="{atributo(slug)}/index.html">{html.escape(site)}/rolo/{html.escape(slug)}/</a></p>\n'
                 + corpo)
    paginas_de_parte_antiga(partes, slug, titulo, raiz_corpus, saida)

    doc = preencher(
        template,
        {
            "HTML_LANG": lang_html,
            "TITULO": html.escape(titulo),
            "TITULO_PAGINA": html.escape(titulo_pagina),
            "AUTOR": html.escape(_autores(autor)),
            "DESCRICAO": atributo(descricao),
            "META_TAGS": meta_tags(meta) + "\n" + busca,
            "SLUG": atributo(slug),
            "APP_HREF": atributo(href_app(slug, site)),
            "AVISO_ROLO": aviso_rolo(href_app(slug, site)),
            "MD_HREF": atributo(md_href),
            "FICHA": ficha_html(meta, slug, md_href, site),
            "CORPO": corpo,
            "FONTE_CSS": css_fonte,
        },
    )
    saida.mkdir(parents=True, exist_ok=True)
    destino = saida / f"{slug}.html"
    destino.write_text(doc, encoding="utf-8")
    if gemeo_md:
        # o .md ao lado: rota de leitura mais crua possível, para qualquer máquina
        (saida / f"{slug}.md").write_text(bruto, encoding="utf-8")
    return {
        "slug": slug,
        "titulo": titulo,
        "autor": autor,
        "colecao": entrada["arquivo"].split("/")[0],
        "sub": "/".join(entrada["arquivo"].split("/")[1:-1]),
        "idioma": lang_html,
        # a abreviatura é por OBRA, não global: cada tradução tem a sua
        # ("1Cor" na Almeida, "1Co" alhures) e é ela que forma a âncora
        "abrev": meta.get("abbrev") or meta.get("abrev", ""),
        # os trechos noutra lingua, para o indice-raiz poder conta-los
        "language_also": meta.get("language_also", ""),
        # estantes extras onde a obra também deve ser encontrada — ver
        # gerar_indice(). O arquivo continua morando num lugar só.
        "tambem_em": entrada.get("tambem_em") or [],
        "bytes": destino.stat().st_size,
        "headings": n_head,
        "md_href": md_href,
        "partes": len(partes),
        "partes_grandes": grandes,
        "urn": str(meta.get("urn") or ""),
        # capítulo e seção de Diels-Kranz ("59 B"), para /urn/?DK 59 B 12
        "dk": str(meta.get("dk") or ""),
        # o prefixo das âncoras de versículo desta obra (anchor-gn-1-1 -> "gn"),
        # para o resolvedor de URN levar "bible.Gen.alm-por1:1.1" ao versículo
        "ancora": (re.search(r'id="anchor-([a-z0-9]+)-\d+-\d+"', corpo) or [None, ""])[1],
    }

# ---------------------------------------------------------------- coleção (era)
def nome_bonito(bruto: str) -> str:
    s = re.sub(r"^\d+[_\-.\s]+", "", bruto)
    return s.replace("_", " ").replace("-", " ").strip() or bruto

def achatar(s: str) -> str:
    """Só para COMPARAR nomes de pasta com títulos de obra: sem acento, sem
    pontuação, minúsculo. Nunca usado para exibir nada."""
    import unicodedata
    s = unicodedata.normalize("NFD", s)
    s = "".join(c for c in s if unicodedata.category(c) != "Mn")
    return re.sub(r"[^a-z0-9]", "", s.lower())

def shift(md: str, delta: int) -> str:
    if delta <= 0:
        return md
    return re.sub(r"^(#{1,})(\s)", lambda m: "#" * (len(m.group(1)) + delta) + m.group(2), md, flags=re.M)

def gerar_colecao(nome: str, entradas: list[dict], raiz_corpus: Path, template: str,
                  saida: Path, css_fonte: str) -> dict:
    """Um arquivo por era, autocontido, fonte embutida: a cópia de sobrevivência.
    Pastas viram headings (isomorfismo pasta<->heading); o arquivo é rebaixado."""
    from collections import Counter
    # quantos arquivos moram em cada pasta: uma pasta com um arquivo só costuma
    # ser mero invólucro da obra, e repetiria o título dela
    conta = Counter("/".join(e["arquivo"].split("/")[:-1]) for e in entradas)

    pedacos = [f"# {nome_bonito(nome)}"]
    anterior: list[str] = []
    for e in sorted(entradas, key=lambda x: x["arquivo"]):
        caminho = raiz_corpus / e["arquivo"]
        if not caminho.exists():
            continue
        partes = e["arquivo"].split("/")
        pastas = partes[1:-1]
        _, md = separar_yaml(caminho.read_text(encoding="utf-8"))
        md = md.strip()

        # pasta que só embrulha um arquivo homônimo não vira heading: seria dizer
        # "Economics / Economics" e gastar um nível de profundidade à toa
        m = re.search(r"^#\s+(.*)$", md, re.M)
        titulo_arquivo = m.group(1).strip() if m else ""
        if (
            pastas
            and conta["/".join(partes[:-1])] == 1
            and achatar(nome_bonito(pastas[-1])) == achatar(titulo_arquivo)
        ):
            pastas = pastas[:-1]

        # emite APENAS os níveis que mudaram em relação à obra anterior — senão
        # "Moralistas" reaparece uma vez por obra, 142 vezes seguidas
        comum = 0
        while comum < len(pastas) and comum < len(anterior) and pastas[comum] == anterior[comum]:
            comum += 1
        for i in range(comum, len(pastas)):
            pedacos.append(f"{'#' * (i + 2)} {nome_bonito(pastas[i])}")
        anterior = pastas

        pedacos.append(shift(md, len(pastas) + 1))
    md_total = "\n\n".join(pedacos)
    corpo, n_head = corpo_html(md_total)
    doc = preencher(
        template,
        {
            "HTML_LANG": "pt-BR",
            "TITULO": html.escape(nome_bonito(nome)),
            "TITULO_PAGINA": html.escape(nome_bonito(nome)),
            "AUTOR": f"{len(entradas)} obras",
            "DESCRICAO": atributo(f"{nome_bonito(nome)} — {len(entradas)} obras · Pedra Angular"),
            "META_TAGS": '<meta name="generator" content="gerador_rolo.py — Pedra Angular">',
            "SLUG": atributo(nome.lower()),
            "APP_HREF": atributo(href_app()),
            "AVISO_ROLO": aviso_rolo(),
            "MD_HREF": atributo(f"{nome_bonito(nome)}.md"),
            "FICHA": f"        <dt>Obras</dt><dd>{len(entradas)}</dd>\n"
                     f"        <dt>Formato</dt><dd>rolo-coleção autocontido (fonte embutida, zero rede)</dd>",
            "CORPO": corpo,
            "FONTE_CSS": css_fonte,
        },
    )
    saida.mkdir(parents=True, exist_ok=True)
    destino = saida / f"{nome_bonito(nome)}.html"
    destino.write_text(doc, encoding="utf-8")
    (saida / f"{nome_bonito(nome)}.md").write_text(md_total, encoding="utf-8")
    return {"nome": nome_bonito(nome), "obras": len(entradas), "bytes": destino.stat().st_size,
            "headings": n_head, "arquivo": destino.name}

# ---------------------------------------------------------------- índice
# A CASCA das páginas de índice. Antes daqui elas eram texto sobre fundo fixo:
# sem troca de tema, sem A−/A+, sem sumário, sem foco de teclado — enquanto a
# página de uma obra tinha tudo isso. Quem chegava por /rolo/BIBLIAS/Grego.html
# não tinha os controles que tinha em /rolo/<obra>.html, e a diferença não se
# explicava por nada: as duas são páginas do mesmo rolo.
#
# Agora as duas usam os mesmos tokens, os mesmos três temas e a mesma Barra
# Angular (Φ · A− · A+ · Ξ). As chaves de localStorage são as MESMAS do motor
# das obras (`pa:tema`, `pa:fonte`), então o tema e o corpo de letra escolhidos
# no índice seguem a pessoa para dentro da obra, e vice-versa.
#
# Corpo de letra é MULTIPLICADOR (--ui-escala-fonte), nunca pixel fixo: quem
# aumentou a letra no aparelho não é ignorado.
def casca_css(prefixo: str = "") -> str:
    return """<style>
@font-face{font-family:'Cardo';font-weight:400;font-style:normal;font-display:swap;
  src:url(""" + prefixo + """fontes/Cardo-Regular.woff2) format('woff2');
  unicode-range:""" + FAIXA_SUPLEMENTO + """;}
:root{
  --ui-fundo:#0A1220;--ui-texto:#EAE3D3;--ui-acento:#C9A227;
  --ui-superficie:rgba(255,255,255,.05);--ui-linha:rgba(255,255,255,.16);
  --ui-escala-fonte:1;
  --ui-mono:ui-monospace,Consolas,'Courier New',monospace;
}
/* Acento próprio do pergaminho: o #C9A227 dos outros dois dá 1,89:1 sobre
   este fundo claro — abaixo até do piso de 3:1 para elemento não textual, e
   é a cor do anel de foco. #5c4710 é o mesmo ouro escurecido até 6,95:1. */
[data-theme=pergaminho]{--ui-fundo:#EAE3D3;--ui-texto:#241E14;--ui-acento:#5c4710;
  --ui-superficie:rgba(0,0,0,.045);--ui-linha:rgba(0,0,0,.16);}
[data-theme=petroleo]{--ui-fundo:#0E2E33;--ui-texto:#DCEEEF;
  --ui-superficie:rgba(255,255,255,.05);--ui-linha:rgba(255,255,255,.14);}
*{box-sizing:border-box;}
body{background:var(--ui-fundo);color:var(--ui-texto);font-family:'Cardo',Georgia,serif;
  margin:0;padding:0 0 5rem;font-size:calc(1rem*var(--ui-escala-fonte));}
.w{max-width:760px;margin:0 auto;padding:0 1rem;}
h1{color:var(--ui-acento);font-size:calc(1.6rem*var(--ui-escala-fonte));}
h2{font-size:calc(1.1rem*var(--ui-escala-fonte));border-bottom:1px dashed var(--ui-linha);
  padding-bottom:.3rem;margin-top:2.2rem;scroll-margin-top:5rem;}
ul{list-style:none;padding:0;}
li{padding:.45rem 0;border-bottom:1px dotted var(--ui-linha);}
a{color:var(--ui-texto);}
a:hover{color:var(--ui-acento);}
pre{font-family:var(--ui-mono);font-size:calc(.78rem*var(--ui-escala-fonte));line-height:1.6;
  white-space:pre-wrap;background:var(--ui-superficie);border-left:2px solid var(--ui-acento);
  padding:.9rem 1rem;overflow-wrap:anywhere;}
.md{font-family:var(--ui-mono);font-size:calc(.68rem*var(--ui-escala-fonte));opacity:.6;margin-left:.5rem;}
.n{font-family:var(--ui-mono);font-size:calc(.7rem*var(--ui-escala-fonte));opacity:.65;}

/* ---- Barra Angular: Φ · A− · A+ · (temas) · Ξ ---- */
.barra-angular{position:sticky;top:0;z-index:20;background:var(--ui-fundo);
  border-bottom:1px solid var(--ui-linha);}
.barra-angular>div{max-width:760px;margin:0 auto;display:flex;align-items:center;
  gap:.4rem;flex-wrap:wrap;padding:.5rem 1rem;}
.ui-botao-barra{min-width:2.75rem;min-height:2.75rem;padding:.4rem .6rem;
  border:2px solid currentColor;border-radius:.5rem;background:none;color:var(--ui-acento);
  font-family:'Cardo',Georgia,serif;font-size:calc(1.25rem*var(--ui-escala-fonte));font-weight:700;
  line-height:1;cursor:pointer;display:inline-flex;align-items:center;justify-content:center;
  text-decoration:none;-webkit-tap-highlight-color:transparent;}
.ui-botao-barra--tema{font-family:var(--ui-mono);font-weight:400;
  font-size:calc(.78rem*var(--ui-escala-fonte));}
.ui-botao-barra[aria-pressed=true]{background:var(--ui-superficie);}
""" + CSS_AVISO_ROLO + """
.ui-botao-barra--app{font-family:var(--ui-mono);font-weight:700;letter-spacing:.04em;
  text-transform:uppercase;font-size:calc(.78rem*var(--ui-escala-fonte));}
.barra-espaco{flex:1 1 0;}
:focus-visible{outline:2px solid var(--ui-acento);outline-offset:2px;}
.pular{position:absolute;left:-9999px;}
.pular:focus{left:0;top:0;z-index:50;padding:.6rem 1rem;background:var(--ui-acento);
  color:var(--ui-fundo);border-radius:0 0 .5rem 0;}
.sumario{max-width:760px;margin:.75rem auto 0;padding:.6rem 1rem;background:var(--ui-superficie);
  border:1px solid var(--ui-linha);border-radius:.5rem;}
.sumario[hidden]{display:none;}
.sumario ul{margin:0;}
.sumario li{border:none;padding:.3rem 0;}
@media (prefers-reduced-motion:reduce){
  *,*::before,*::after{animation-duration:.01ms!important;animation-iteration-count:1!important;
    transition-duration:.01ms!important;scroll-behavior:auto!important;}
}
</style>"""

CASCA_JS = """<script>
(function(){
  var R=document.documentElement;
  function ler(k){try{return localStorage.getItem(k);}catch(e){return null;}}
  function guardar(k,v){try{localStorage.setItem(k,v);}catch(e){}}
  /* tema e corpo aplicados ANTES do primeiro desenho: sem piscar */
  var t=ler('pa:tema'); if(t) R.setAttribute('data-theme',t);
  var f=parseFloat(ler('pa:fonte')); if(f) R.style.setProperty('--ui-escala-fonte',f);

  document.addEventListener('DOMContentLoaded',function(){
    function aplicarTema(nome){
      R.setAttribute('data-theme',nome); guardar('pa:tema',nome);
      document.querySelectorAll('[data-tema]').forEach(function(b){
        b.setAttribute('aria-pressed', b.dataset.tema===nome?'true':'false');
      });
    }
    document.querySelectorAll('[data-tema]').forEach(function(b){
      b.addEventListener('click',function(){aplicarTema(b.dataset.tema);});
    });
    aplicarTema(R.getAttribute('data-theme')||'noite');

    /* A− / A+ : multiplicador entre 0,8 e 2,6 — nunca pixel fixo */
    function ajustar(d){
      var a=parseFloat(getComputedStyle(R).getPropertyValue('--ui-escala-fonte'))||1;
      var n=Math.min(2.6,Math.max(.8,+(a+d).toFixed(2)));
      R.style.setProperty('--ui-escala-fonte',n); guardar('pa:fonte',n);
    }
    var bm=document.getElementById('ui-menos'); if(bm) bm.addEventListener('click',function(){ajustar(-.1);});
    var bM=document.getElementById('ui-mais');  if(bM) bM.addEventListener('click',function(){ajustar(.1);});

    /* Ξ = a estrutura desta página, montada a partir dos <h2> que já existem.
       Sem <h2> na página, o botão se retira em vez de abrir um painel vazio. */
    var painel=document.getElementById('ui-sumario'), botao=document.getElementById('ui-xi');
    if(painel&&botao){
      var hs=[].slice.call(document.querySelectorAll('.w h2'));
      if(!hs.length){ botao.hidden=true; return; }
      var ul=document.createElement('ul');
      hs.forEach(function(h,i){
        if(!h.id) h.id='secao-'+i;
        var li=document.createElement('li'), a=document.createElement('a');
        a.href='#'+h.id; a.textContent=h.textContent;
        li.appendChild(a); ul.appendChild(li);
      });
      painel.appendChild(ul);
      botao.addEventListener('click',function(){
        var abrir=painel.hidden;
        painel.hidden=!abrir;
        botao.setAttribute('aria-expanded',abrir?'true':'false');
      });
    }
  });
})();
</script>"""

def agrupar_por_pasta(obras: list[dict], colecao: str) -> dict[str, list[dict]]:
    """Agrupa as obras por pasta, subindo enquanto a pasta embrulhar uma só.

    470 das 547 pastas do corpus (86%) guardam um arquivo único. Agrupando pelo
    caminho literal, cada uma vira um título de seção que só repete — logo
    abaixo, sozinho — o título da própria obra: "Epicteto/Diatribes (1)",
    "Epicteto/Encheiridion (1)", cinco vezes seguidas.

    Pior quando o nome da pasta perdeu o título no slug: a pasta
    "Grego/Moralistas/Plutarco/The" é Περὶ τοῦ Ε τοῦ ἐν Δελφοῖς, e o índice
    anunciava "Plutarco/The". Subindo um nível, a pasta-invólucro desaparece do
    índice e a obra aparece pelo título que está no seu YAML.

    Sobe em cadeia, contando as obras AO NÍVEL OU ABAIXO de cada prefixo — por
    isso não pára num avô que também embrulha um só."""
    from collections import Counter

    ao_nivel_ou_abaixo: Counter[str] = Counter()
    for o in obras:
        sub = o.get("sub") or ""
        partes = sub.split("/") if sub else []
        for i in range(len(partes) + 1):
            ao_nivel_ou_abaixo["/".join(partes[:i])] += 1

    grupos: dict[str, list[dict]] = {}
    for o in obras:
        chave = o.get("sub") or ""
        while "/" in chave and ao_nivel_ou_abaixo[chave] <= 1:
            chave = chave.rsplit("/", 1)[0]
        # último nível que ainda embrulha uma obra só: cai na raiz do acervo
        if chave and "/" not in chave and ao_nivel_ou_abaixo[chave] <= 1:
            chave = ""
        grupos.setdefault(chave or colecao, []).append(o)
    return grupos


def rotulo_grupo(chave: str) -> str:
    """"Grego/Estoicismo/Epicteto" -> "Grego / Estoicismo / Epicteto".

    Barra colada lê como uma palavra só; com espaço, o leitor de tela faz a
    pausa e o olho separa os níveis."""
    return " / ".join(bilingue(nome_bonito(p)) for p in chave.split("/"))


# ------------------------------------------------------ rótulos bilíngues
# O rolo é a via de leitura de quem chega pela URL crua, e nem todo mundo que
# chega lê português. Os nomes ESTRUTURAIS de pasta — o acervo e o idioma —
# ganham o par em inglês, porque são eles que dizem onde a pessoa está.
#
# É a mesma ideia de `rotuloDaPasta` em src/lib/i18n.ts, e pela mesma razão: a
# pasta é navegação, não conteúdo. As obras seguem intocadas, cada uma na
# língua em que foi escrita.
#
# LISTA FECHADA DE PROPÓSITO. Nome que não estiver aqui sai só em português,
# porque do terceiro nível em diante as pastas são nomes próprios — Epicteto,
# Platão, Moralistas — e "traduzir" isso seria estragá-los. Acervo novo aparece
# com o próprio nome, como no app.
ROTULO_EN = {
    # acervo
    "BIBLIAS": "Bibles",
    "FILOSOFIA": "Philosophy",
    "PSICOLOGIA": "Psychology",
    "LITERATURA": "Literature",
    "ALICERCES": "Foundations",
    "PERSONAGENS": "Figures",
    "GERAL": "General",
    # idioma (o segundo nível de todo acervo)
    "Ingles": "English",
    "Grego": "Greek",
    "Portugues": "Portuguese",
    "Latim": "Latin",
    "Hebraico": "Hebrew",
    "Aramaico": "Aramaic",
    "Arabe": "Arabic",
    "Frances": "French",
    "Alemao": "German",
    # escola e categoria (terceiro nível): substantivos comuns, traduzem limpo
    "Aristotelismo": "Aristotelianism",
    "Biografia e Doxografia": "Biography and Doxography",
    "Escolastica": "Scholasticism",
    "Espiritualidade": "Spirituality",
    "Estoicismo": "Stoicism",
    "Estoicismo Latino": "Latin Stoicism",
    "Filosofia Classica": "Classical Philosophy",
    "Filosofia Republicana": "Republican Philosophy",
    "Epistemologia Genetica": "Genetic Epistemology",
    "Historico Cultural": "Cultural-Historical",
    # LITERATURA: o terceiro nível é o gênero, não a escola
    "Tragedia Grega": "Greek Tragedy",
    "Epica Grega": "Greek Epic",
    "Ficcao Cientifica": "Science Fiction",
    # ALICERCES: o terceiro nível é a esfera de quem emitiu o texto
    "Internacional": "International",
    "Iluminismo": "Enlightenment",
    "Idealismo Alemao": "German Idealism",
    "Jovens Hegelianos": "Young Hegelians",
    "Filosofia Analitica": "Analytic Philosophy",
    "Moderna": "Modern",
    "Moralistas": "Moralia",
    "Neoplatonismo e Tardia": "Neoplatonism and Late Antiquity",
    "Patristica": "Patristics",
    "Platonismo": "Platonism",
    "Platonismo Medio": "Middle Platonism",
    "Renascimento": "Renaissance",
    "Interlineares Grego": "Greek Interlinears",
    "Interlineares Hebraico": "Hebrew Interlinears",
    "Interlineares Latim": "Latin Interlinears",
    "Interlineares Frances": "French Interlinears",
    "Interlineares Ingles": "English Interlinears",
    "Antigo Testamento Grego": "Greek Old Testament",
    "Novo Testamento Grego": "Greek New Testament",
    # NAO ENTRAM AQUI as edicoes -- Almeida 1911, Vulgata Clementina,
    # Douay Rheims, Biblia Hebraica WLC, Biblia Livre, Traducao Brasileira
    # 1917. Sao nomes proprios de edicao; "traduzi-los" seria inventar uma
    # edicao que nao existe. Idem autor e titulo de obra, do quarto nivel
    # em diante.
}

# Busca achatada (sem acento, sem caixa, sem pontuacao) porque a mesma pasta
# aparece como BIBLIAS no caminho e Biblias no titulo, e como
# "Estoicismo_Latino" no disco e "Estoicismo Latino" depois do nome_bonito.
_ROTULO_EN_ACHATADO = {achatar(k): v for k, v in ROTULO_EN.items()}


def bilingue(nome: str) -> str:
    """"Grego" -> "Grego · Greek"; desconhecido -> só o nome.

    O separador é o mesmo "·" que o app usa em "Idioma · Language", e o
    português vem primeiro: o projeto é brasileiro, o inglês é o alcance."""
    en = _ROTULO_EN_ACHATADO.get(achatar(nome))
    return f"{nome} · {en}" if en and achatar(en) != achatar(nome) else nome


# Nome em português do código BCP 47, só para exibir. A raiz declarava
# "português, grego, latim e hebraico" à mão — e por isso não citava o inglês,
# que é o MAIOR idioma do acervo. Agora a frase é montada a partir do que os
# arquivos dizem, e um idioma novo aparece sozinho.
NOMES_IDIOMA = {
    "pt-BR": "português", "en": "inglês", "grc": "grego antigo", "el": "grego moderno",
    "la": "latim", "he": "hebraico", "arc": "aramaico", "ar": "árabe", "ru": "russo",
    "fr": "francês", "de": "alemão", "es": "espanhol", "it": "italiano",
}

# Famílias de <id> observadas no catálogo. A regra vale mais que a lista: quem
# conhece a família monta o endereço sem baixar 1043 linhas. Cada família traz a
# contagem e um exemplo REAL, tirado do próprio catálogo — se uma família mudar
# de tamanho ou sumir, a página conta isso sozinha.
FAMILIAS_ID = [
    (re.compile(r"^biblia-\d\d-"), "biblia-<NN>-<livro>-<idioma>-<versão>-<ano>"),
    (re.compile(r"^biblia-hebraica-wlc-"), "biblia-hebraica-wlc-<NN>-<livro>"),
    (re.compile(r"^vulgata-clementina-"), "vulgata-clementina-<abrev>-lat-<editor>-<ano>"),
    (re.compile(r"^douay-rheims-"), "douay-rheims-<abrev>-eng-<editor>-<ano>"),
    (re.compile(r"^personagem-"), "personagem-<nome>"),
    # o ano pode ser intervalo (1935-37) ou "sd" (sine data, sem data na fonte):
    # exigir \d{4} no fim jogaria 57 obras latinas para fora sem motivo
    (re.compile(r"-(eng|grc|lat|por|heb|ara|la)-"),
     "<autor>-<obra>-<idioma>-<editor ou tradutor>-<ano ou sd>"),
]


def familias_de_id(fichas: list[dict]) -> list[tuple[str, int, str]]:
    """(padrão, quantas, exemplo real) — na ordem do mais comum ao menos."""
    achados: dict[str, list[str]] = {}
    for f in fichas:
        for rx, padrao in FAMILIAS_ID:
            if rx.search(f["slug"]):
                achados.setdefault(padrao, []).append(f["slug"])
                break
        else:
            # Dizer a verdade vale mais que forçar todo id numa família: estes
            # entraram antes da convenção e não têm segmento de idioma. Quem
            # monta endereço por padrão precisa saber que a exceção existe.
            achados.setdefault(
                "(anteriores à convenção — sem segmento de idioma)", []
            ).append(f["slug"])
    return sorted(
        ((p, len(ids), sorted(ids)[0]) for p, ids in achados.items()),
        key=lambda x: -x[1],
    )


def carimbo_da_geracao() -> str:
    """Data e commit. Sem isso não há como distinguir a página recém-gerada de
    uma resposta de cache antigo — e a contagem de obras deixa de ser auditável."""
    import datetime, subprocess

    data = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    commit = os.environ.get("GITHUB_SHA", "")
    if not commit:
        try:
            commit = subprocess.run(
                ["git", "rev-parse", "HEAD"], capture_output=True, text=True, timeout=5
            ).stdout.strip()
        except Exception:
            commit = ""
    return f"{data}, commit {commit[:8]}" if commit else data


def gerar_catalogo_enxuto(fichas: list[dict], saida: Path, site: str) -> list[tuple[str, int]]:
    """/rolo/catalogo/: o catálogo em pedaços que cabem numa leitura (2026-09-30).

    O livros/catalogo.json completo (292 KB) é o que o app usa, e passava da
    regra dos 80 KB justamente na porta que o Pórtico manda uma IA ler primeiro.
    Aqui: um JSON por acervo, só id, título, autor e idioma, e um índice com os
    endereços por extenso. Acervo que passe do limite divide pelo 1º nível de
    pasta. Devolve (arquivo, KB) de cada pedaço."""
    carimbo = carimbo_da_geracao()
    pasta = saida / "catalogo"
    pasta.mkdir(parents=True, exist_ok=True)
    grupos: dict[str, list[dict]] = {}
    for f in fichas:
        col = "GERAL" if f["colecao"].endswith(".md") else f["colecao"]
        grupos.setdefault(col, []).append(f)

    def entrada(f):
        return {"id": f["slug"], "titulo": f["titulo"], "autor": f["autor"], "idioma": f["idioma"]}

    def escrever(nome, obras):
        dados = {"_gerado": carimbo, "acervo": nome,
                 "endereco_da_obra": f"{site}/rolo/<id>.html",
                 "obras": [entrada(f) for f in obras]}
        texto = json.dumps(dados, ensure_ascii=False, separators=(",", ":"))
        (pasta / f"{nome}.json").write_text(texto, encoding="utf-8")
        return len(texto.encode("utf-8"))

    pedacos = []
    for col, obras in sorted(grupos.items()):
        tam = escrever(col, obras)
        if tam > LIMITE_PARTE:
            (pasta / f"{col}.json").unlink()
            por_sub: dict[str, list[dict]] = {}
            for f in obras:
                por_sub.setdefault((f.get("sub") or "_").split("/")[0] or "_", []).append(f)
            for sub, lista in sorted(por_sub.items()):
                nome = f"{col}_{sub}"
                pedacos.append((nome, escrever(nome, lista) // 1024, len(lista)))
        else:
            pedacos.append((col, tam // 1024, len(obras)))

    indice = {"_gerado": carimbo,
              "sobre": "Catálogo do acervo Pedra Angular em pedaços que cabem numa leitura. "
                       "O completo, usado pelo app: " + f"{site}/livros/catalogo.json",
              "endereco_da_obra": f"{site}/rolo/<id>.html",
              "endereco_da_passagem": f"{site}/rolo/<id>.html#anchor-<referência> ou #marker-<endereço>",
              "pedacos": [{"acervo": n, "obras": q, "url": f"{site}/rolo/catalogo/{n}.json"} for n, _, q in pedacos]}
    (pasta / "index.json").write_text(json.dumps(indice, ensure_ascii=False, indent=1), encoding="utf-8")

    linhas = cabeca("Catálogo", "../")
    linhas.append("<h1>Catálogo — Pedra Angular</h1>")
    linhas.append(f"<p>O acervo em pedaços que cabem numa leitura: id, título, autor e idioma de cada obra. "
                  f"O endereço de uma obra é <code>{html.escape(site)}/rolo/&lt;id&gt;.html</code>. "
                  f"O catálogo completo, que o app usa, é "
                  f"<a href=\"{site}/livros/catalogo.json\">{html.escape(site)}/livros/catalogo.json</a>.</p><ul>")
    for n, kb, q in pedacos:
        url = f"{site}/rolo/catalogo/{n}.json"
        linhas.append(f'<li><a href="{atributo(url)}">{html.escape(url)}</a> <span class=n>— {q} obras · {kb} KB</span></li>')
    linhas.append(f"</ul><p class=n>Gerado em {html.escape(carimbo)}</p>\n</div></body></html>")
    (pasta / "index.html").write_text("\n".join(linhas), encoding="utf-8")
    return [(n, kb) for n, kb, _ in pedacos]


RESOLVEDOR_URN = r"""<script>
/* /urn/?<urn>[:<passagem>] -> a obra no rolo, na passagem. Sem JavaScript, a
   lista abaixo faz o mesmo trabalho à mão. */
(function () {
  var q = decodeURIComponent((location.search || location.hash).replace(/^[?#]/, '').replace(/\+/g, ' ')).trim();
  /* "DK 59 B 12": a numeração de Kranz, a que se cita hoje. Leva ao arquivo
     que declara `dk: 59 B`, mesmo quando ele segue a numeração de 1922. */
  var dk = q.match(/^DK\s*(\d{1,2})[\s,.]*(?:([ABC])\s*)?(\d+[a-z]?)?$/i);
  if (!dk && !/^urn:cts:/.test(q)) return;
  var saida = document.getElementById('resolvendo');
  saida.hidden = false;
  if (dk) {
    fetch('dk.json').then(function (r) { return r.json(); }).then(function (mapa) {
      /* Capítulo sem divisão A/B ("14") atende "DK 14, 8" e também "DK 14 A 8". */
      var obras = (dk[2] && mapa[+dk[1] + ' ' + dk[2].toUpperCase()]) || mapa[String(+dk[1])] || [];
      var pass = dk[3] ? '#marker-' + dk[3].toLowerCase() : '';
      if (!obras.length) { saida.textContent = 'Este número de Diels-Kranz ainda não está no acervo: ' + q; return; }
      if (obras.length === 1) { location.replace('/rolo/' + obras[0][0] + '.html' + pass); return; }
      saida.innerHTML = q + ' está em ' + obras.length + ' edições do acervo:<ul>' + obras.map(function (o) {
        return '<li><a href="/rolo/' + o[0] + '.html' + pass + '">' + o[1] + '</a></li>';
      }).join('') + '</ul>';
    });
    return;
  }
  fetch('mapa.json').then(function (r) { return r.json(); }).then(function (mapa) {
    var p = q.split(':');                       // urn cts ns obra [passagem]
    var obra = p.slice(0, 4).join(':'), pass = p.slice(4).join(':');
    var e = mapa[obra];
    if (!e) {                                    // URN de obra, sem edição: as edições
      var eds = Object.keys(mapa).filter(function (u) { return u.indexOf(obra + '.') === 0; });
      if (!eds.length) { saida.textContent = 'URN não encontrada: ' + q; return; }
      if (eds.length === 1) { obra = eds[0]; e = mapa[obra]; }
      else {
        saida.innerHTML = 'Esta obra tem ' + eds.length + ' edições no acervo:<ul>' + eds.map(function (u) {
          return '<li><a href="?' + u + (pass ? ':' + pass : '') + '">' + u + '</a> — ' + mapa[u][2] + '</li>';
        }).join('') + '</ul>';
        return;
      }
    }
    var alvo = '/rolo/' + e[0] + '.html', m;
    if (pass) {
      if (e[1] && (m = pass.match(/^(\d+)[.:](\d+)$/))) alvo += '#anchor-' + e[1] + '-' + m[1] + '-' + m[2];
      else alvo += '#marker-' + pass;
    }
    location.replace(alvo);
  });
})();
</script>"""


def gerar_urn(fichas: list[dict], saida: Path, site: str) -> int:
    """/urn/ (Fase 6): a URN de cada obra leva a ela. Listas estáticas por
    espaço de nomes (legíveis sem JavaScript, cada uma cabendo numa leitura),
    o mapa em JSON e o resolvedor. /urn/urn:cts:… cai no 404, que manda para cá."""
    pasta = saida.parent / "urn"
    pasta.mkdir(parents=True, exist_ok=True)
    com_urn = sorted((f for f in fichas if f.get("urn")), key=lambda f: f["urn"])
    mapa = {f["urn"]: [f["slug"], f.get("ancora", ""), f["titulo"]] for f in com_urn}
    (pasta / "mapa.json").write_text(json.dumps(mapa, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    # "59 B" -> [[slug, título], …]: o resolvedor aceita "DK 59 B 12"
    mapa_dk: dict[str, list] = {}
    for f in sorted(fichas, key=lambda f: f["slug"]):
        if f.get("dk"):
            mapa_dk.setdefault(f["dk"], []).append([f["slug"], f["titulo"]])
    (pasta / "dk.json").write_text(json.dumps(mapa_dk, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")

    grupos: dict[str, list[dict]] = {}
    for f in com_urn:
        ns = f["urn"].split(":")[2]
        if ns == "pedraAngular":
            ns += "-biblia" if ":bible." in f["urn"] else ""
        grupos.setdefault(ns, []).append(f)
    listas = []
    for ns, fs in sorted(grupos.items()):
        # cada lista cabe numa leitura: parte em pedaços de 180 obras
        for k in range(0, len(fs), 180):
            nome = ns if len(fs) <= 180 else f"{ns}-{k // 180 + 1}"
            linhas = cabeca(f"URN — {nome}", "../rolo/")
            linhas.append(f"<h1>URN — {html.escape(nome)}</h1><p><a href=\"./\">todas as listas</a></p><ul>")
            for f in fs[k:k + 180]:
                url = f"{site}/rolo/{f['slug']}.html"
                linhas.append(f'<li><code>{html.escape(f["urn"])}</code> → <a href="{atributo(url)}">'
                              f'{html.escape(url)}</a> <span class=n>— {html.escape(f["titulo"])}</span></li>')
            linhas.append("</ul></div></body></html>")
            (pasta / f"{nome}.html").write_text("\n".join(linhas), encoding="utf-8")
            listas.append((nome, len(fs[k:k + 180])))

    ex = [("urn:cts:greekLit:tlg0059.tlg007.perseus-grc2:216a", "Platão, Sofista 216a"),
          ("urn:cts:pedraAngular:bible.Matt.alm-por1:23.23", "Mateus 23:23, Almeida 1911"),
          ("urn:cts:pedraAngular:bible.Gen", "Gênesis: as edições do acervo")]
    linhas = cabeca("Endereço por URN", "../rolo/")
    linhas += [
        "<h1>Endereço por URN</h1>",
        '<p id="resolvendo" hidden>Procurando…</p>',
        "<p>Toda obra do acervo tem uma URN no padrão CTS (a mesma gramática do Perseus). "
        "Obra que está num catálogo (greekLit, latinLit) usa a URN de lá, com a edição do Pedra "
        "Angular (<code>.pa-por1</code>); a Bíblia usa <code>urn:cts:pedraAngular:bible.&lt;livro OSIS&gt;"
        ".&lt;edição&gt;</code>; o resto, <code>urn:cts:pedraAngular:paNNNN.paNNN</code>. Uma URN publicada "
        "não muda nunca.</p>",
        f"<p>Para ir direto: <code>{html.escape(site)}/urn/?&lt;urn&gt;</code>, e para uma passagem, "
        "<code>:&lt;passagem&gt;</code> no fim (<code>:216a</code>, <code>:1.1</code>; na Bíblia, "
        "<code>capítulo.versículo</code>).</p><ul>",
        *[f'<li><a href="{atributo(site + "/urn/?" + u)}">{html.escape(site)}/urn/?{html.escape(u)}</a> '
          f'<span class=n>— {html.escape(r)}</span></li>' for u, r in ex],
        "</ul><p>Os pré-socráticos também se acham pelo número de Diels-Kranz, na numeração de "
        "Kranz (5ª ed. em diante), mesmo quando a edição do acervo é a de 1922, que numera os "
        "capítulos de outro jeito:</p><ul>",
        f'<li><a href="{atributo(site + "/urn/?DK%2059%20B%2012")}">{html.escape(site)}/urn/?DK 59 B 12</a> '
        '<span class=n>— Anaxágoras, B 12 (no Diels de 1922, o capítulo 46)</span></li>',
        "</ul><h2>Todas as URNs (sem JavaScript)</h2><ul>",
        *[f'<li><a href="{atributo(n)}.html">{html.escape(site)}/urn/{html.escape(n)}.html</a> '
          f'<span class=n>— {q} obras</span></li>' for n, q in listas],
        f'</ul><p class=n>Mapa completo, para programas: <a href="mapa.json">{html.escape(site)}/urn/mapa.json</a></p>',
        RESOLVEDOR_URN, "</div></body></html>",
    ]
    (pasta / "index.html").write_text("\n".join(linhas), encoding="utf-8")
    return len(com_urn)


def gerar_404(destino: Path, site: str) -> None:
    """A página de endereço inexistente do site inteiro (o GitHub Pages serve
    /404.html). Antes era a do GitHub, em inglês e fora dos temas de contraste."""
    linhas = cabeca_leve("Página não encontrada", "pt-BR", "/rolo/") + [
        "<h1>Página não encontrada</h1>",
        "<p>Este endereço não existe no Pedra Angular. Todo endereço de obra e de "
        "passagem que já foi publicado continua valendo; se você chegou por um link "
        "antigo, confira se ele foi copiado inteiro.</p>",
        "<ul>",
        f'<li><a href="{site}/">{html.escape(site)}/</a> <span class=n>— o leitor</span></li>',
        f'<li><a href="{site}/rolo/">{html.escape(site)}/rolo/</a> <span class=n>— a estante inteira, em HTML puro</span></li>',
        f'<li><a href="{site}/rolo/catalogo/">{html.escape(site)}/rolo/catalogo/</a> <span class=n>— o catálogo</span></li>',
        f'<li><a href="{site}/portico/">{html.escape(site)}/portico/</a> <span class=n>— como o acervo é feito</span></li>',
        "</ul>",
        '<p lang="en" class=n>Page not found. The library is at /rolo/ and the reader at /.</p>',
        f"<p class=n>Gerado em {html.escape(carimbo_da_geracao())}</p>",
        # /urn/urn:cts:… não existe como arquivo: o resolvedor mora em /urn/?…
        "<script>if (/^\\/urn\\/urn:cts:/.test(location.pathname))"
        " location.replace('/urn/?' + decodeURIComponent(location.pathname.slice(5)));</script>",
        "</div></body></html>",
    ]
    destino.write_text("\n".join(linhas), encoding="utf-8")


def gerar_redirecionamentos(mapa: dict[str, str], fichas: list[dict], saida: Path) -> int:
    """Páginas de id aposentado.

    A Regra 0 diz que id publicado não muda — e não muda mesmo: ele continua
    respondendo. O que muda é o que ele responde. Um id que nasceu por engano
    (a mesma obra catalogada duas vezes, uma por estante) não pode simplesmente
    sumir, porque links já podem estar circulando; mas também não deve seguir
    fingindo ser uma obra à parte e inflando a contagem do acervo.

    A página diz em TEXTO para onde ir, antes de redirecionar: quem lê sem
    executar nada — que é o leitor-alvo do /rolo — precisa da resposta no
    corpo, não num cabeçalho que não vai seguir."""
    por_slug = {f["slug"]: f for f in fichas}
    escritas = 0
    for velho, canonico in mapa.items():
        destino = por_slug.get(canonico)
        if not destino:
            print(f"  ! redirecionamento sem destino: {velho} -> {canonico}", file=sys.stderr)
            continue
        linhas = cabeca(
            destino["titulo"],
            extra_head=(
                f'<link rel="canonical" href="{atributo(canonico)}.html">'
                f'<meta http-equiv="refresh" content="3; url={atributo(canonico)}.html">'
                '<meta name="robots" content="noindex">'
            ),
        )
        linhas += [
            # o Φ saiu do <h1> e virou botão na barra, como nas demais páginas
            "<h1>Endereço antigo</h1>",
            f"<p>Esta obra tem um endereço canônico: "
            f'<a href="{atributo(canonico)}.html">{html.escape(destino["titulo"])}</a> '
            f"(<code>{html.escape(canonico)}</code>).</p>",
            f"<p class=n>O identificador <code>{html.escape(velho)}</code> apontava para o "
            "mesmo texto, catalogado duas vezes por aparecer em duas estantes. Continua "
            "respondendo para não quebrar links já feitos, mas não conta como obra à parte "
            "no acervo.</p>",
            f'<p><a href="{atributo(canonico)}.html">Ir para a obra →</a></p>',
            "<p class=n style='margin-top:3rem'>Ὁ Διαφορεύς παρῆν</p></div></body></html>",
        ]
        (saida / f"{velho}.html").write_text("\n".join(linhas), encoding="utf-8")
        escritas += 1
    return escritas


def gerar_pagina_abreviaturas(fichas: list[dict], saida: Path) -> int:
    """A âncora de versículo nasce da abreviatura, e a abreviatura varia POR
    TRADUÇÃO — a Almeida escreve "1Cor" onde outra escreve "1Co". Uma lista
    global dos 66 livros seria simples e estaria errada: o que endereça a
    passagem é a abreviatura daquela obra. Por isso a tabela é abreviatura ->
    obras que a usam."""
    por_abrev: dict[str, list[dict]] = {}
    for f in fichas:
        if f.get("abrev"):
            por_abrev.setdefault(f["abrev"], []).append(f)
    if not por_abrev:
        return 0

    linhas = cabeca("Abreviaturas")
    linhas.append("<h1>Φ Abreviaturas de âncora</h1>")
    linhas.append(
        f'<p>{len(por_abrev)} abreviaturas em {sum(len(v) for v in por_abrev.values())} obras. '
        '<a href="index.html">← raiz</a></p>'
    )
    linhas.append(
        "<pre>"
        + html.escape(
            "A âncora de uma passagem é   #anchor-<abrev em minúsculas>-<capítulo>-<versículo>\n"
            "  ex.: abrev Gn  ->  /rolo/biblia-01-genesis-por-alm1911-1911.html#anchor-gn-1-1\n\n"
            "A abreviatura é da OBRA, não do livro bíblico: traduções diferentes\n"
            "abreviam diferente (1Cor / 1Co / 1Ep.Cor). A de cada obra está na\n"
            "ficha da sua própria página e no campo abrev: do seu .md."
        )
        + "</pre>"
    )
    for abrev in sorted(por_abrev, key=str.lower):
        obras = sorted(por_abrev[abrev], key=lambda x: x["titulo"])
        linhas.append(f"<h2>{html.escape(abrev)}</h2>")
        linhas.append(f"<p class=n>âncora <code>#anchor-{html.escape(abrev.lower())}-&lt;cap&gt;-&lt;v&gt;</code> · {len(obras)} obra(s)</p>")
        linhas.append("<ul>")
        for o in obras:
            lang_obra = f' lang="{atributo(o["idioma"])}"' if o.get("idioma") else ""
            linhas.append(
                f'<li><a href="{atributo(o["slug"])}.html"{lang_obra}>{html.escape(o["titulo"])}</a></li>'
            )
        linhas.append("</ul>")
    linhas.append("<p class=n style='margin-top:3rem'>Ὁ Διαφορεύς παρῆν</p></div></body></html>")
    (saida / "abreviaturas.html").write_text("\n".join(linhas), encoding="utf-8")
    return len(por_abrev)


SITE_APP = "https://pedraangular.app.br"


def href_app(slug: str = "", site: str = SITE_APP) -> str:
    """O endereço da obra no app: `#/livro/<id>` (o id do catálogo é eterno).
    Sem slug, a biblioteca do app. Absoluto de propósito: o rolo também anda
    solto (pendrive, pasta), e de lá só o endereço inteiro chega ao app."""
    raiz = site.rstrip("/") + "/"
    return f"{raiz}#/livro/{slug}" if slug else raiz


def botao_app(href: str, classe: str = "ui-botao-barra ui-botao-barra--app") -> str:
    """"Ir para o app": o Google indexa os rolos, não o app (uma SPA entrega
    casca vazia ao robô), então quem chega pela busca cai no rolo. Este botão
    leva da página indexada ao leitor de verdade, já na obra."""
    return (f'<a class="{classe}" href="{atributo(href)}"'
            ' aria-label="Ir para o app: abrir esta obra no leitor Pedra Angular">Ir para o app</a>')


def aviso_rolo(app: str = "") -> str:
    """O aviso a quem caiu no rolo pela busca (pedido do Διαφορεύς, 2026-12-17):
    dizer com clareza o que é esta página (HTML estático, endereço que não
    muda, feito para buscador e IA lerem) e mandar o humano para o app.
    Mesmo texto no rolo da obra (rolo_template.html, {{AVISO_ROLO}}), nas
    partes e no índice. `app` vazio: o aviso aponta a biblioteca do app."""
    obra = bool(app)
    href = app or href_app()
    return (
        '<aside class="aviso-rolo" aria-label="Sobre esta página">'
        '<p class="aviso-rolo-titulo">Que bom ter você aqui! '
        + ('Esta é a obra em forma de rolo.' if obra else 'Estes são os rolos do Pedra Angular.')
        + '</p>'
        '<p>Um rolo é uma página simples, feita para durar: o texto inteiro está escrito '
        'nela, num endereço que nunca muda, pronto para buscadores e inteligências '
        'artificiais lerem. <strong>Para quem veio ler, o lugar é o app</strong>, com '
        'sumário, notas, busca, letra do tamanho que você quiser e leitura em voz alta, '
        'até sem internet. De graça e sem cadastro.</p>'
        f'<p><a class="aviso-rolo-botao" href="{atributo(href)}">'
        + ('Ler esta obra no app →' if obra else 'Abrir a biblioteca no app →') + '</a></p>'
        '<p class="aviso-rolo-en" lang="en">A plain, permanent copy for search engines and AI. '
        'Reading? The app is nicer.</p>'
        '</aside>'
    )

CSS_AVISO_ROLO = """.aviso-rolo{max-width:760px;margin:.75rem auto 0;padding:.8rem 1rem;
  border:2px solid var(--ui-acento);border-radius:.5rem;background:var(--ui-superficie);
  font-size:calc(.95rem*var(--ui-escala-fonte));line-height:1.5;}
.aviso-rolo p{margin:.3rem 0;}
.aviso-rolo-titulo{font-weight:700;color:var(--ui-acento);}
.aviso-rolo-botao{display:inline-flex;align-items:center;min-height:2.75rem;padding:.4rem .9rem;
  border:2px solid var(--ui-acento);border-radius:.5rem;color:var(--ui-acento);font-weight:700;
  text-decoration:none;}
.aviso-rolo-en{font-size:.85em;opacity:.8;}
@media print{.aviso-rolo{display:none;}}"""


def barra_angular(prefixo: str = "", app: str = "") -> str:
    """A Barra Angular — Φ · A− · A+ · (temas) · Ξ.

    Ordem fixa e não negociável (NORMAS.md, LEI 8 e N61): Φ na extremidade
    esquerda, Ξ na direita, o corpo do texto no meio, e o que for específico
    desta superfície (os três temas) entre A+ e Ξ.

    Φ é a coleção: leva ao índice-raiz dos rolos, de qualquer profundidade.
    Ξ é a estrutura desta página: o sumário montado pelo script da casca.
    Os dois são LETRAS, não ícones — acompanham tema e corpo de graça.

    "Ir para o app" vem logo depois de A+ (o específico fica entre A+ e Ξ):
    `app` é o endereço da obra no app; vazio, a biblioteca do app."""
    return (
        '<nav class="barra-angular" aria-label="Controles de leitura"><div>'
        f'<a class="ui-botao-barra" href="{atributo(prefixo)}index.html"'
        ' aria-label="Abrir o índice dos rolos">Φ</a>'
        '<button class="ui-botao-barra" id="ui-menos" type="button"'
        ' aria-label="Diminuir letra">A−</button>'
        '<button class="ui-botao-barra" id="ui-mais" type="button"'
        ' aria-label="Aumentar letra">A+</button>'
        + botao_app(app or href_app()) +
        '<span class="barra-espaco"></span>'
        '<button class="ui-botao-barra ui-botao-barra--tema" type="button"'
        ' data-tema="noite" aria-pressed="false">Noite</button>'
        '<button class="ui-botao-barra ui-botao-barra--tema" type="button"'
        ' data-tema="pergaminho" aria-pressed="false">Pergaminho</button>'
        '<button class="ui-botao-barra ui-botao-barra--tema" type="button"'
        ' data-tema="petroleo" aria-pressed="false">Petróleo</button>'
        '<button class="ui-botao-barra" id="ui-xi" type="button" aria-label="Abrir sumário"'
        ' aria-expanded="false" aria-controls="ui-sumario">Ξ</button>'
        "</div></nav>"
    )


def cabeca(titulo: str, prefixo: str = "", extra_head: str = "", descricao: str = "",
           canonico: str = "", app: str = "") -> list[str]:
    """Abre a página de índice já com a casca inteira. Fecha com
    `</div></body></html>` — um `</div>` só, o do `.w`, como antes.

    `extra_head` entra logo depois do <title>: é por onde as páginas de
    redirecionamento passam canonical, refresh e noindex sem precisar montar
    um <head> próprio — foi um <head> montado à mão que ficou para trás na
    primeira versão desta casca e derrubou o deploy."""
    return [
        "<!DOCTYPE html><html lang=pt-BR data-theme=noite><head><meta charset=UTF-8>",
        '<meta name="viewport" content="width=device-width, initial-scale=1.0">',
        f"<title>{html.escape(titulo)} · Pedra Angular</title>",
        cabeca_busca(descricao, canonico),
        extra_head,
        casca_css(prefixo),
        CASCA_JS,
        "</head><body>",
        '<a class=pular href="#conteudo">Pular para o conteúdo</a>',
        barra_angular(prefixo, app),
        '<nav id="ui-sumario" class="sumario" hidden aria-label="Sumário desta página"></nav>',
        aviso_rolo(app),
        '<div class=w id=conteudo>',
    ]

# Exemplos de passagem da raiz: (id, âncora, o que é). Só entram os que existem
# no catálogo gerado — um exemplo que não abre é pior que nenhum.
EXEMPLOS_PASSAGEM = [
    ("biblia-40-mateus-grc-sblgnt-2010", "anchor-mt-23-23", "Mateus 23:23, grego (SBLGNT)"),
    ("biblia-01-genesis-por-alm1911-1911", "anchor-gn-1-1", "Gênesis 1:1, português (Almeida 1911)"),
    ("platao-sophist-grc-john-burnet-1905", "marker-216a", "Platão, Sofista 216a, grego (Stephanus)"),
    ("aristoteles-etica-a-nicomaco-grc-ingram-bywater-1894", "marker-1094a", "Aristóteles, Ética a Nicômaco 1094a (Bekker)"),
    ("epicteto-encheiridion-grc-heinrich-schenkl-1916", "marker-1.1", "Epicteto, Encheirídion 1.1, grego"),
]


def gerar_indice(fichas: list[dict], saida: Path, colecoes: list[dict],
                 catalogo_path: Path | None = None, site: str = "https://pedraangular.app.br") -> None:
    """Índice em dois andares, e o mapa antes da lista.

    Listar 893 obras custa ~66 mil caracteres mesmo no formato mais enxuto —
    o tamanho É a quantidade de obras, e não há compressão que resolva. Quem lê
    a página com orçamento limitado (um modelo de linguagem, tipicamente) corta
    no meio e sai com uma lista parcial achando que viu tudo.

    A saída é não depender da lista: os primeiros parágrafos ensinam o PADRÃO
    dos endereços. Quem lê só o começo já sabe montar a URL de qualquer obra e
    de qualquer passagem — e sabe em qual sub-índice procurar o resto."""
    por_colecao: dict[str, list[dict]] = {}
    for f in fichas:
        # obra solta na raiz de livros/ não é um acervo: seu "acervo" seria o
        # próprio nome do arquivo, e viraria um IMPRESSOES_APP.md.html
        chave = "GERAL" if f["colecao"].endswith(".md") else f["colecao"]
        por_colecao.setdefault(chave, []).append(f)

        # FICHA DE REMISSÃO. Um interlinear hebraico-português pertence às duas
        # estantes: quem chega pelo hebraico e quem chega pelo português têm que
        # achá-lo. Antes isso era feito catalogando a obra duas vezes — dois ids
        # para um arquivo, e o acervo relatando uma obra a mais do que tem.
        #
        # Aqui a obra continua sendo UMA (um id, um arquivo, uma contagem) e
        # ganha uma entrada extra no índice da outra estante, apontando para o
        # mesmo endereço. É o que uma biblioteca faz com um cartão de remissão:
        # o livro está numa prateleira só, a ficha está em duas.
        for extra in f.get("tambem_em") or []:
            partes = [p for p in extra.split("/") if p]
            if not partes:
                continue
            copia = dict(f)
            copia["colecao"] = partes[0]
            copia["sub"] = "/".join(partes[1:])
            copia["remissao"] = True
            # onde o arquivo realmente mora, para a ficha poder dizer de onde veio
            copia["colecao_real"] = "/".join(x for x in (f["colecao"], f["sub"]) if x)
            por_colecao.setdefault(partes[0], []).append(copia)

    total = len(fichas)
    exemplo = next((f for f in fichas if f["slug"].startswith("biblia-")), fichas[0] if fichas else None)
    slug_ex = exemplo["slug"] if exemplo else "id-da-obra"

    # ---------------- fatos, todos derivados ----------------
    from collections import Counter

    idiomas = Counter(f["idioma"] for f in fichas)
    frase_idiomas = ", ".join(
        f"{NOMES_IDIOMA.get(cod, cod)} ({n})" for cod, n in idiomas.most_common()
    )
    # AS LINGUAS QUE MORAM DENTRO DE OUTRAS. O censo conta uma lingua por
    # obra, e por isso o aramaico nao aparecia em lugar nenhum: ele nao tem
    # obra propria no acervo, tem CAPITULOS dentro de livros hebraicos. Um
    # idioma que o acervo tem e nao cita e um idioma que ninguem acha.
    outras = Counter()
    for f in fichas:
        cod = (f.get("language_also") or "").split()[:1]
        if cod:
            outras[cod[0]] += 1
    frase_outras = ", ".join(
        f"{NOMES_IDIOMA.get(c, c)} ({k} obra{'s' if k > 1 else ''})"
        for c, k in outras.most_common()
    )
    n_abrev = len({f["abrev"] for f in fichas if f.get("abrev")})
    if catalogo_path and catalogo_path.exists():
        kb = catalogo_path.stat().st_size / 1024
        n_entradas = len(json.loads(catalogo_path.read_text(encoding="utf-8"))["livros"])
        preco_catalogo = f"({kb:.0f} KB, {n_entradas} entradas)"
    else:
        preco_catalogo = ""
    carimbo = carimbo_da_geracao()

    # ---------------- índice-raiz: mapa + sete linhas ----------------
    linhas = cabeca("Rolos")
    linhas.append("<h1>Rolos — Pedra Angular</h1>")
    linhas.append(
        f"<p>{total} obras em {frase_idiomas}."
        + (f" Dentro delas há trechos em {frase_outras}: capítulos inteiros "
           "que mudam de língua no meio do livro, declarados na ficha de cada "
           "obra." if frase_outras else "")
        + " Cada obra é um arquivo "
        "estático com o texto escrito no corpo da página: legível sem JavaScript, por "
        "humano, por navegador e por qualquer ferramenta que só busque a URL.</p>"
    )
    # Quem pergunta "o que é este site?" quase nunca lê a página: pergunta a
    # uma IA, que busca a URL e resume o que achar. Se o começo do arquivo só
    # explica sintaxe de endereço, o resumo sai correto e inútil — fala de
    # rotas, não do que a pessoa ganha abrindo. Estes dois parágrafos vêm
    # ANTES do mapa técnico de propósito: são a parte que sobrevive a um
    # resumo curto, e a que responde a pergunta que foi realmente feita.
    linhas.append(
        "<h2>O que é isto · What this is</h2>\n"
        "<p><strong>Pedra Angular</strong> (<a href=\"https://pedraangular.app.br\">"
        "pedraangular.app.br</a>) é uma biblioteca de textos-fonte de filosofia e "
        "das escrituras, de graça, sem cadastro, sem anúncio e sem rastreamento. "
        "Reúne edições em domínio público — Perseus Digital Library, Loeb, "
        "Almeida, Vulgata, Westminster Leningrad Codex, SBLGNT — com a fonte de "
        "cada uma declarada na ficha da própria obra.</p>\n"
        "<p>O endereço abre duas coisas no mesmo domínio. Em "
        "<strong>pedraangular.app.br</strong> roda o leitor: instalável pelo "
        "navegador (sem loja de aplicativos), <strong>funciona sem internet depois "
        "da primeira visita</strong>, guarda onde você parou, e foi feito com "
        "acessibilidade como requisito e não como acabamento — nove temas de alto "
        "contraste medidos por cálculo, três fontes de leitura embutidas no próprio "
        "app (incluindo Atkinson Hyperlegible, para baixa visão, e OpenDyslexic), "
        "tamanho de letra sem teto prático, leitura em voz alta e navegação por "
        "leitor de tela. Em <strong>pedraangular.app.br/rolo</strong> — esta página "
        "— fica a mesma biblioteca em HTML puro, sem JavaScript: é a via de leitura "
        "para máquina, para citação com link permanente e para arquivamento.</p>\n"
        "<p class=n>Projeto de curadoria de uma pessoa só. O texto é de domínio "
        "público; o trabalho é reunir, normalizar e endereçar.</p>"
    )
    # ENDEREÇOS PRONTOS (2026-09-29). Uma IA que lê esta página com uma ferramenta
    # de busca muitas vezes só consegue abrir URL que JÁ apareceu escrita por
    # extenso — não monta endereço a partir de uma regra. Com a regra só num
    # bloco de código e em caminho relativo, chegar a Mateus 23 custava quatro
    # saltos de índice (relato de um Claude no teste de 2026-09-29). Aqui vão
    # os endereços inteiros, clicáveis, antes de qualquer lista.
    existentes = {f["slug"] for f in fichas}
    prontos = [
        f'<li><a href="{site}/rolo/catalogo/">{site}/rolo/catalogo/</a>'
        ' <span class=n>— o catálogo em pedaços por acervo, cada um cabe numa leitura (também em JSON: '
        f'<a href="{site}/rolo/catalogo/index.json">{site}/rolo/catalogo/index.json</a>)</span></li>',
        f'<li><a href="{site}/livros/catalogo.json">{site}/livros/catalogo.json</a>'
        f' <span class=n>— o catálogo inteiro: id, título, autor e arquivo de cada obra {preco_catalogo}</span></li>',
        f'<li><a href="{site}/portico/">{site}/portico/</a>'
        ' <span class=n>— como o acervo é feito e a norma que ele segue; para uma IA, ler primeiro</span></li>',
    ]
    if n_abrev:
        prontos.append(f'<li><a href="{site}/rolo/abreviaturas.html">{site}/rolo/abreviaturas.html</a>'
                       ' <span class=n>— a abreviatura de cada livro, que forma a âncora de versículo</span></li>')
    for slug, ancora, rotulo in EXEMPLOS_PASSAGEM:
        if slug in existentes:
            url = f"{site}/rolo/{slug}.html#{ancora}"
            prontos.append(f'<li><a href="{atributo(url)}">{html.escape(url)}</a>'
                           f' <span class=n>— {html.escape(rotulo)}</span></li>')
    # a mesma passagem numa PARTE: para ferramenta que corta a leitura longa
    mateus = next((f for f in fichas if f["slug"] == "biblia-40-mateus-grc-sblgnt-2010" and f.get("partes")), None)
    if mateus:
        url = f"{site}/rolo/{mateus['slug']}/23.html#anchor-mt-23-23"
        prontos.append(f'<li><a href="{atributo(url)}">{html.escape(url)}</a>'
                       ' <span class=n>— a mesma passagem na página só do capítulo 23: obra longa também sai em '
                       'partes que cabem numa leitura</span></li>')
    linhas.append(
        "<h2>Endereços prontos · Ready-made addresses</h2>\n"
        "<p>Endereços completos, para abrir direto. Troque o id da obra (do catálogo) "
        "e a âncora da passagem para chegar a qualquer ponto do acervo.</p>\n<ul>\n"
        + "\n".join(prontos) + "\n</ul>"
    )
    mapa = [
        "COMO MONTAR UM ENDEREÇO · HOW TO BUILD AN ADDRESS (sem ler a lista inteira)",
        "",
        f"  obra · work ....... {site}/rolo/<id>.html",
        f"                      ex.: {site}/rolo/{slug_ex}.html",
        f"  passagem · passage  {site}/rolo/<id>.html#anchor-<referência>",
        "                      ex.: #anchor-gn-1-1 (Gênesis 1:1), #anchor-mt-23-23 (Mateus 23:23)",
        f"  marcador · marker . {site}/rolo/<id>.html#marker-<endereço>",
        "                      ex.: #marker-327a (Stephanus), #marker-1094a (Bekker), #marker-1.1 (capítulo.seção)",
        f"  parte · part ...... {site}/rolo/<id>/<parte>.html   (obra longa; lista em {site}/rolo/<id>/)",
        "                      ex.: /23.html (capítulo 23), /1.4.html (livro 1, capítulo 4)",
        f"  índice · index .... {site}/rolo/<ACERVO>.html   ex.: {site}/rolo/FILOSOFIA.html",
        f"  markdown de origem  {site}/livros/<caminho>.md",
        f"  catálogo · catalogue  {site}/livros/catalogo.json    {preco_catalogo}",
    ]
    if n_abrev:
        mapa.append(f"  abreviaturas ...... {site}/rolo/abreviaturas.html  ({n_abrev} abreviaturas)")
    mapa += [
        "",
        "O <id> é o mesmo do catálogo e nunca muda depois de publicado.",
        "",
        "GRAMÁTICA DO <id> (famílias observadas no catálogo, com contagem e exemplo real)",
        "",
    ]
    for padrao, n, ex in familias_de_id(fichas):
        mapa.append(f"  {n:>5}  {padrao}")
        mapa.append(f"         ex.: {ex}")
    mapa += [
        "",
        f"Gerado em {carimbo}.",
    ]
    linhas.append("<pre>" + html.escape("\n".join(mapa)) + "</pre>")

    if colecoes:
        linhas.append("<h2>Coleções · Bundles <span class=n>(arquivo único, offline, fonte embutida)</span></h2><ul>")
        for c in colecoes:
            linhas.append(
                f'<li><a href="colecoes/{html.escape(c["arquivo"])}">{html.escape(c["nome"])}</a>'
                f' <span class=n>{c["obras"]} obras · {c["bytes"]/1e6:.1f} MB</span></li>'
            )
        linhas.append("</ul>")

    linhas.append("<h2>Acervos · Collections</h2><ul>")
    for colecao in sorted(por_colecao):
        obras = por_colecao[colecao]
        # só o primeiro nível: "Aristotelismo", não
        # "Aristotelismo/Aristoteles/Etica_a_Nicomaco" — aqui a função é dar a
        # feição do acervo em uma linha, não enumerar a estante
        subs = sorted({(o.get("sub") or "").split("/")[0] for o in obras} - {""})
        subs = [bilingue(nome_bonito(s)) for s in subs]
        detalhe = (
            f" <span class=n>— {', '.join(subs[:7])}{'…' if len(subs) > 7 else ''}</span>"
            if subs else ""
        )
        linhas.append(
            f'<li><a href="{atributo(colecao)}.html">{html.escape(bilingue(colecao))}</a>'
            f' <span class=n>{contagem(obras)}</span>{detalhe}</li>'
        )
    linhas.append("</ul>")
    if n_abrev:
        linhas.append(
            f'<h2>Referência · Reference</h2>\n<ul>\n'
            f'<li><a href="abreviaturas.html">Abreviaturas de âncora</a>'
            f' <span class=n>{n_abrev} abreviaturas</span></li>\n</ul>'
        )
    # O colofão marca CURADORIA, não tradução: fecha tanto a obra que Διαφορεύς
    # traduziu quanto a que apenas reuniu. Quem quer a distinção real lê o campo
    # "Tradutor" na ficha de cada obra.
    linhas.append(
        f"<p class=n style='margin-top:3rem'>Gerado em {html.escape(carimbo)}</p>\n"
        "<p class=n>Ὁ Διαφορεύς παρῆν — marca de curadoria; a tradução, quando há, "
        "está no campo Tradutor da ficha de cada obra.</p>\n</div></body></html>"
    )
    (saida / "index.html").write_text("\n".join(linhas), encoding="utf-8")

    # ---------------- a árvore de índices por acervo ----------------
    paginas = 0
    for colecao in sorted(por_colecao):
        paginas += gerar_no_indice(por_colecao[colecao], colecao, (), saida, carimbo)
    print(f"  índices: {paginas} páginas (raiz + árvore de acervos)")


# Uma página de índice que não cabe na leitura é uma página que mente por
# omissão: em agosto de 2026 uma instância externa leu FILOSOFIA.html (232 KB,
# 609 obras em lista plana), recebeu o conteúdo truncado no meio dos Moralistas
# em inglês e concluiu, com confiança, que "Plutarco em grego, nesse site,
# aparentemente não existe" — e que o catálogo estaria defasado, com obras
# "escondidas". Nenhuma das duas coisas era verdade: o texto acabou antes da
# leitura chegar lá.
#
# Orçamento em BYTES, não em número de obras: o que trunca é o tamanho. ~350 B
# por obra listada, então 80 KB comportam ~200 obras — e o corte cai onde o
# acervo realmente se ramifica, sem inventar um nível a mais só para obedecer a
# uma contagem redonda.
ORCAMENTO_INDICE = 80_000


def contagem(itens: list[dict]) -> str:
    """"154 obras" ou "154 obras · 1 remissão".

    Remissão não é obra: se entrasse na mesma soma, a contagem dos ramos
    passaria a somar mais que o acervo, e não haveria como saber qual dos dois
    números está errado."""
    n = sum(1 for o in itens if not o.get("remissao"))
    r = len(itens) - n
    fora = f"{n} {'obra' if n == 1 else 'obras'}"
    if r:
        fora += f" · {r} {'remissão' if r == 1 else 'remissões'}"
    return fora


def gerar_no_indice(obras: list[dict], colecao: str, caminho: tuple[str, ...],
                    saida: Path, carimbo: str) -> int:
    """Escreve a página deste nó e, se ele delegar, a dos filhos. Devolve
    quantas páginas escreveu.

    Lista as OBRAS quando a página resultante cabe no orçamento; senão lista os
    FILHOS com suas contagens — é o comportamento de `listar_filhos` do MCP
    virando arquivo estático. Um nó sem filhos sempre lista as obras, custe o
    que custar: melhor uma página grande que uma página que não leva a lugar
    nenhum."""
    profundidade = len(caminho)
    prefixo = "../" * profundidade  # de volta à raiz /rolo/
    titulo = " / ".join([bilingue(colecao)] + [bilingue(nome_bonito(p)) for p in caminho])

    # filhos = próximo segmento de `sub` depois de `caminho`
    filhos: dict[str, list[dict]] = {}
    proprias: list[dict] = []  # obras que moram exatamente aqui
    for o in obras:
        partes = [p for p in (o.get("sub") or "").split("/") if p]
        if len(partes) > profundidade:
            filhos.setdefault(partes[profundidade], []).append(o)
        else:
            proprias.append(o)

    # A descrição nomeia os autores mais presentes: quem busca "Hobbes latim"
    # tem de achar "Hobbes" e "latim" nesta página, e não só no título da obra.
    freq = Counter(_autores(o.get("autor")) for o in obras if _autores(o.get("autor")))
    nomes = [n for n, _ in freq.most_common(10)]
    descricao = (f"{' / '.join([nome_bonito(colecao)] + [nome_bonito(p) for p in caminho])}: "
                 f"{len(obras)} obra{'s' if len(obras) != 1 else ''}"
                 + (f" de {', '.join(nomes)}" + (" e outros" if len(freq) > len(nomes) else "") if nomes else "")
                 + ". Texto integral, gratuito, na língua original e em tradução. Pedra Angular.")
    linhas = cabeca(titulo, prefixo, descricao=descricao)
    # O Φ saiu do <h1> e virou botão na barra: aqui ele era enfeite mudo, lá
    # ele abre a coleção. Um Φ por página, e ele faz alguma coisa.
    linhas.append(f"<h1>{html.escape(titulo)}</h1>")

    # trilha: cada nível clicável, para subir sem adivinhar a URL
    trilha = [f'<a href="{prefixo}index.html">Rolos</a>']
    for i in range(profundidade + 1):
        alvo = "../" * (profundidade - i) + ((colecao + ".html") if i == 0 else caminho[i - 1] + ".html")
        rotulo = bilingue(colecao) if i == 0 else bilingue(nome_bonito(caminho[i - 1]))
        trilha.append(f'<a href="{atributo(alvo)}">{html.escape(rotulo)}</a>'
                      if i < profundidade else html.escape(rotulo))
    linhas.append(f"<p>{contagem(obras)} · " + " / ".join(trilha) + "</p>")
    linhas.append(
        "<pre>" + html.escape(
            "obra · work ....... /rolo/<id>.html\n"
            "passagem · passage  /rolo/<id>.html#anchor-<referência>\n"
            "marcador · marker . /rolo/<id>.html#marker-<endereço>\n"
            f"\nGerado em {carimbo}."
        ) + "</pre>"
    )

    def linhas_das_obras() -> list[str]:
        fora: list[str] = []
        for sub, itens in sorted(agrupar_por_pasta(obras, colecao).items()):
            itens = sorted(itens, key=lambda x: x["titulo"])
            # o rótulo do grupo é relativo a este nó: repetir "Grego /
            # Moralistas" em toda seção de uma página que já se chama assim
            # gasta linha e não informa nada
            relativo = "/".join(sub.split("/")[profundidade:]) if sub != colecao else ""
            if relativo:
                fora.append(f"<h2>{html.escape(rotulo_grupo(relativo))}</h2>")
                fora.append(f"<p class=n>{contagem(itens)}</p>")
            fora.append("<ul>")
            for o in itens:
                autor = f' <span class=n>— {html.escape(o["autor"])}</span>' if o["autor"] else ""
                # separador antes do link .md: sem ele o texto extraído da
                # página fecha "— Epictetusmd", nome e rótulo grudados
                md = (
                    f' <span class=n>·</span> '
                    f'<a class=md href="{atributo(prefixo + o["md_href"])}">md</a>'
                    if o.get("md_href") else ""
                )
                lang_obra = f' lang="{atributo(o["idioma"])}"' if o.get("idioma") else ""
                # a remissao se declara: e a mesma obra da outra estante, nao
                # uma segunda edicao. Sem isso, quem le a lista conta duas.
                marca = (
                    ' <span class=n>· também em '
                    + html.escape(rotulo_grupo(o["colecao_real"]))
                    + "</span>"
                ) if o.get("remissao") else ""
                fora.append(
                    f'<li><a href="{atributo(prefixo + o["slug"])}.html"{lang_obra}>'
                    f'{html.escape(o["titulo"])}</a>{autor}{marca}{md}</li>'
                )
            fora.append("</ul>")
        return fora

    corpo_obras = linhas_das_obras()
    tamanho = len("\n".join(linhas + corpo_obras).encode("utf-8"))
    delega = bool(filhos) and tamanho > ORCAMENTO_INDICE

    escritas = 1
    if not delega:
        linhas += corpo_obras
    else:
        # pasta do nó atual, onde as páginas-filhas vão morar
        pasta = colecao if profundidade == 0 else caminho[-1]
        linhas.append("<h2>Ramos · Branches</h2>")
        linhas.append(
            f"<p class=n>Esta página lista os ramos, não as obras: em lista plana "
            f"seriam {len(obras)} itens ({tamanho/1024:.0f} KB), e leitura por "
            f"ferramenta costuma truncar antes do fim.</p>"
        )
        linhas.append("<ul>")
        for nome in sorted(filhos):
            linhas.append(
                f'<li><a href="{atributo(pasta)}/{atributo(nome)}.html">'
                f'{html.escape(bilingue(nome_bonito(nome)))}</a> '
                f'<span class=n>{contagem(filhos[nome])}</span></li>'
            )
        linhas.append("</ul>")
        if proprias:
            # obra que mora no próprio nó não tem ramo para onde ir
            linhas.append("<h2>Nesta pasta · In this folder</h2>")
            linhas.append("<ul>")
            for o in sorted(proprias, key=lambda x: x["titulo"]):
                lang_obra = f' lang="{atributo(o["idioma"])}"' if o.get("idioma") else ""
                autor = f' <span class=n>— {html.escape(o["autor"])}</span>' if o["autor"] else ""
                linhas.append(
                    f'<li><a href="{atributo(prefixo + o["slug"])}.html"{lang_obra}>'
                    f'{html.escape(o["titulo"])}</a>{autor}</li>'
                )
            linhas.append("</ul>")

    linhas.append(f"<p class=n style='margin-top:3rem'>Gerado em {html.escape(carimbo)}</p>")
    linhas.append("<p class=n>Ὁ Διαφορεύς παρῆν</p></div></body></html>")

    destino = saida / (f"{colecao}.html" if profundidade == 0
                       else Path(colecao, *caminho[:-1], f"{caminho[-1]}.html"))
    destino.parent.mkdir(parents=True, exist_ok=True)
    destino.write_text("\n".join(linhas), encoding="utf-8")

    if delega:
        for nome, filhas in filhos.items():
            escritas += gerar_no_indice(filhas, colecao, caminho + (nome,), saida, carimbo)
    return escritas

# ---------------------------------------------------------------- piloto
PILOTO = [
    # Bíblia — três traduções portuguesas, grego, hebraico
    "biblia-01-genesis-por-alm1911-1911",
    "biblia-19-salmos-por-alm1911-1911",
    "biblia-40-mateus-por-alm1911-1911",
    "biblia-43-joao-por-alm1911-1911",
    "biblia-45-romanos-por-alm1911-1911",
    "biblia-01-genesis-por-blivre-2018",
    "biblia-19-salmos-por-tb1917-1917",
    # Filosofia grega
    "platao-a-republica-grc-john-burnet-1905",
    "platao-apologia-de-socrates-grc-john-burnet-1903",
    "platao-fedon-grc-john-burnet-1903",
    "epicteto-encheiridion-grc-heinrich-schenkl-1916",
    # Latim
    "agostinho-de-civitate-dei-lat-latinlibrary-sd",
    "tomas-de-aquino-summa-theologica-prima-pars-lat-latinlibrary-sd",
    # Personagem: índice à parte, formato diferente das obras — precisa ser
    # testado junto, não depois
    "personagem-aristoteles-estagira",
]

def escolher_piloto(livros: list[dict]) -> list[dict]:
    """Pega os ids listados; completa com uma amostra representativa por coleção,
    incluindo de propósito a obra mais pesada do corpus (teste de peso)."""
    por_id = {l["id"]: l for l in livros}
    escolhidos: list[dict] = [por_id[i] for i in PILOTO if i in por_id]
    vistos = {l["id"] for l in escolhidos}

    def add(l):
        if l and l["id"] not in vistos:
            escolhidos.append(l)
            vistos.add(l["id"])

    # amostra por sub-coleção ainda não representada
    por_sub: dict[str, list[dict]] = {}
    for l in livros:
        partes = l["arquivo"].split("/")
        if len(partes) > 1:
            por_sub.setdefault("/".join(partes[:2]), []).append(l)
    for sub in sorted(por_sub):
        if not any(x["arquivo"].startswith(sub + "/") for x in escolhidos):
            add(sorted(por_sub[sub], key=lambda x: x["arquivo"])[0])
    return escolhidos

# ---------------------------------------------------------------- main
# Um sitemap aceita até 50.000 endereços (e 50 MB). Em 2026-12-14 o nosso tinha
# 44.324 — a três levas de livros de passar do teto, e passado o teto o Google
# recusa o ARQUIVO INTEIRO, não só o excesso. Vai dividido, com folga.
LIMITE_SITEMAP = 40_000


def _escrever_urlset(destino: Path, urls: list[str]) -> None:
    linhas = ['<?xml version="1.0" encoding="UTF-8"?>',
              '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">']
    for u in urls:
        linhas.append(f"  <url><loc>{html.escape(u)}</loc></url>")
    linhas.append("</urlset>")
    destino.write_text("\n".join(linhas) + "\n", encoding="utf-8")


def gerar_sitemap(saida: Path, site: str) -> int:
    """Lista para o buscador TODA página do rolo que vale indexar.

    Sem isto o acervo é invisível: o Google descobre páginas seguindo links de
    fora, e um projeto novo não tem links de fora. As 1097 obras existem, são
    HTML puro e legível, e ninguém sabe que existem. O sitemap é o caminho que
    substitui o link que não há.

    A lista sai de VARRER O QUE FOI ESCRITO, e não de recompor a conta a
    partir das fichas: assim ela não pode divergir do que está no disco. Páginas
    com `noindex` ficam de fora — são os ids aposentados, que existem para
    responder a endereços antigos e não para aparecer na busca duas vezes.

    Desde 2026-12-14 sai em DOIS grupos, sob um índice (sitemap.xml):
      sitemap-obras.xml      a raiz, os índices e as obras inteiras (~3 mil)
      sitemap-partes-N.xml   as páginas de capítulo (~40 mil), em fatias
    O Search Console relata cada arquivo à parte: dá para ver se as OBRAS
    entram no índice, sem que 40 mil capítulos escondam o número. E o teto de
    50 mil endereços por arquivo deixa de ser um precipício.
    """
    raiz = site.rstrip("/")
    obras = [raiz + "/"]          # a raiz, que é o app
    partes: list[str] = []
    for caminho in sorted(saida.rglob("*.html")):
        rel = caminho.relative_to(saida).as_posix()
        # amostra só a cabeça: o corpo de uma obra pode ter megabytes
        with caminho.open("r", encoding="utf-8", errors="replace") as fh:
            cabeca_do_arquivo = fh.read(4096)
        if "noindex" in cabeca_do_arquivo:
            continue
        url = f"{raiz}/rolo/{rel}"
        # pasta de partes = /rolo/<id>/, a única que tem index.html dentro
        eh_parte = (caminho.parent != saida and caminho.name != "index.html"
                    and (caminho.parent / "index.html").exists())
        (partes if eh_parte else obras).append(url)

    destino = saida.parent
    for velho in destino.glob("sitemap-*.xml"):
        velho.unlink()
    arquivos = []
    _escrever_urlset(destino / "sitemap-obras.xml", obras)
    arquivos.append("sitemap-obras.xml")
    for n, ini in enumerate(range(0, len(partes), LIMITE_SITEMAP), start=1):
        nome = f"sitemap-partes-{n}.xml"
        _escrever_urlset(destino / nome, partes[ini:ini + LIMITE_SITEMAP])
        arquivos.append(nome)

    # O índice fica na RAIZ do site, e não dentro de /rolo: um sitemap só pode
    # listar endereços do próprio diretório para baixo, e ele precisa listar a
    # raiz. Mesmo nome de antes: o robots.txt e o Search Console não mudam.
    linhas = ['<?xml version="1.0" encoding="UTF-8"?>',
              '<sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">']
    for nome in arquivos:
        linhas.append(f"  <sitemap><loc>{html.escape(raiz)}/{nome}</loc></sitemap>")
    linhas.append("</sitemapindex>")
    (destino / "sitemap.xml").write_text("\n".join(linhas) + "\n", encoding="utf-8")
    return len(obras) + len(partes)


def main() -> int:
    ap = argparse.ArgumentParser(description="Gera rolos estáticos legíveis sem JavaScript.")
    ap.add_argument("--corpus", type=Path, default=CORPUS_PADRAO)
    ap.add_argument("--template", type=Path, default=TEMPLATE_PADRAO)
    ap.add_argument("--saida", type=Path, default=SAIDA_PADRAO)
    ap.add_argument("--fontes", type=Path, default=FONTES_PADRAO)
    ap.add_argument("--site", default="https://pedraangular.app.br",
                    help="domínio publicado, para o sitemap")
    ap.add_argument("--piloto", action="store_true", help="amostra dura de ~30 obras")
    ap.add_argument("--tudo", action="store_true", help="todas as obras do catálogo")
    ap.add_argument("--obra", action="append", default=[], help="id específico (repetível)")
    ap.add_argument("--colecoes", action="store_true", help="também gera os rolos-era autocontidos")
    ap.add_argument(
        "--sem-gemeo-md",
        action="store_true",
        help="não copia o .md ao lado de cada rolo; aponta para /livros/ (uso no site, "
        "onde o corpus já está publicado — evita duplicar 98 MB à toa)",
    )
    args = ap.parse_args()

    catalogo = args.corpus / "catalogo.json"
    if not catalogo.exists():
        print(f"catálogo não encontrado: {catalogo}", file=sys.stderr)
        return 1
    livros = json.loads(catalogo.read_text(encoding="utf-8"))["livros"]

    # Personagens vivem num índice à parte (personagens.json), mas são obras do
    # corpus como as outras e têm id publicado — logo, merecem rolo. Ficariam de
    # fora se o gerador olhasse só o catálogo.
    pessoas = args.corpus / "personagens.json"
    if pessoas.exists():
        dados = json.loads(pessoas.read_text(encoding="utf-8"))
        lista = dados if isinstance(dados, list) else next(iter(dados.values()))
        ja = {l["id"] for l in livros}
        for p in lista:
            if p.get("id") and p.get("arquivo") and p["id"] not in ja:
                livros.append(
                    {
                        "id": p["id"],
                        "titulo": p.get("titulo") or p.get("nome") or p["id"],
                        "autor": "",
                        "arquivo": p["arquivo"],
                    }
                )

    template = args.template.read_text(encoding="utf-8")

    if args.obra:
        alvo = [l for l in livros if l["id"] in set(args.obra)]
    elif args.tudo:
        alvo = livros
    else:
        alvo = escolher_piloto(livros)

    args.saida.mkdir(parents=True, exist_ok=True)
    dir_fontes_saida = args.saida / "fontes"
    dir_fontes_saida.mkdir(exist_ok=True)
    # Cardo vai junto: é o suplemento de grego e hebraico do rolo. Sem ela
    # copiada, o @font-face aponta para um arquivo que não existe e o grego
    # volta a cair na fonte do aparelho — em silêncio.
    for nome in ("Atkinson-Regular.woff2", "Atkinson-Bold.woff2", "Cardo-Regular.woff2"):
        origem = args.fontes / nome
        if origem.exists():
            shutil.copy2(origem, dir_fontes_saida / nome)

    css_local = css_fonte_local("fontes")
    print(f"→ {len(alvo)} obras")
    fichas = []
    escrever_casca_compartilhada(args.saida)
    for i, e in enumerate(alvo, 1):
        f = gerar_obra(e, args.corpus, template, args.saida, css_local, gemeo_md=not args.sem_gemeo_md,
                       site=args.site.rstrip("/"))
        if f:
            fichas.append(f)
            if i % 50 == 0 or len(alvo) < 60:
                print(f"  [{i:4}/{len(alvo)}] {f['slug']}  {f['bytes']/1024:.0f} KB")
    # Partes: quantas, e as que nem divididas cabem numa leitura (texto corrido
    # sem título nem marcador). Relatório, não bloqueio: a obra inteira continua lá.
    com_partes = [f for f in fichas if f["partes"]]
    grandes = [(f["slug"], n, kb) for f in fichas for n, kb in f["partes_grandes"]]
    print(f"  partes: {sum(f['partes'] for f in com_partes)} em {len(com_partes)} obras longas; "
          f"{len(grandes)} ainda acima de {LIMITE_PARTE // 1024} KB de texto")
    for slug_g, n, kb in sorted(grandes, key=lambda x: -x[2])[:10]:
        print(f"    ! {slug_g}/{n}: {kb} KB", file=sys.stderr)

    colecoes = []
    if args.colecoes:
        css_emb = css_fonte_embutida(args.fontes)
        por_era: dict[str, list[dict]] = {}
        for l in livros:
            era = l["arquivo"].split("/")[0]
            if era.endswith(".md"):
                continue
            por_era.setdefault(era, []).append(l)
        dir_col = args.saida / "colecoes"
        css_emb_col = css_emb
        for era in sorted(por_era):
            print(f"→ coleção {era} ({len(por_era[era])} obras)…")
            c = gerar_colecao(era, por_era[era], args.corpus, template, dir_col, css_emb_col)
            colecoes.append(c)
            print(f"  {c['arquivo']}  {c['bytes']/1e6:.1f} MB  {c['headings']} headings")

    redirs = json.loads(catalogo.read_text(encoding="utf-8")).get("redirecionamentos") or {}
    if redirs:
        n_red = gerar_redirecionamentos(redirs, fichas, args.saida)
        print(f"  redirecionamentos: {n_red} id(s) aposentado(s) continuam respondendo")
    n_abrev = gerar_pagina_abreviaturas(fichas, args.saida)
    gerar_indice(fichas, args.saida, colecoes, catalogo_path=catalogo, site=args.site.rstrip("/"))
    if n_abrev:
        print(f"  abreviaturas: {n_abrev} → {args.saida/'abreviaturas.html'}")
    pedacos = gerar_catalogo_enxuto(fichas, args.saida, args.site.rstrip("/"))
    maior = max(pedacos, key=lambda p: p[1])
    print(f"  catálogo enxuto: {len(pedacos)} pedaços, o maior {maior[0]} com {maior[1]} KB")
    gerar_404(args.saida.parent / "404.html", args.site.rstrip("/"))
    n_urn = gerar_urn(fichas, args.saida, args.site.rstrip("/"))
    print(f"  urn: {n_urn} obras em {args.saida.parent / 'urn'}")
    print(f"  404: {args.saida.parent/'404.html'}")
    n_sitemap = gerar_sitemap(args.saida, args.site)
    print(f"  sitemap: {n_sitemap} endereços → {args.saida.parent/'sitemap.xml'}")
    total = sum(f["bytes"] for f in fichas)
    print(f"\n✓ {len(fichas)} rolos · {total/1e6:.1f} MB · índice em {args.saida/'index.html'}")

    from collections import Counter
    idiomas = Counter(f["idioma"] for f in fichas)
    print("  idiomas: " + ", ".join(f"{k} {v}" for k, v in idiomas.most_common()))
    if IDIOMAS_DESCONHECIDOS:
        # Não interrompe a publicação — mas a página desses arquivos herdou
        # pt-BR sem ser português, e isso precisa aparecer em algum lugar.
        print("\n  ! idioma não reconhecido (página ficou com lang=pt-BR):", file=sys.stderr)
        for codigo, n in sorted(IDIOMAS_DESCONHECIDOS.items(), key=lambda x: -x[1]):
            print(f"      {codigo!r}: {n} obra(s)", file=sys.stderr)
        print("    → acrescente o código a IDIOMAS_BCP47 ou corrija o front matter.",
              file=sys.stderr)
    return 0

if __name__ == "__main__":
    raise SystemExit(main())

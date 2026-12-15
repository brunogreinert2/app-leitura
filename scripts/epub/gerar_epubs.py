#!/usr/bin/env python3
"""EPUB de cada obra e a página de download que leva a ele.

    python scripts/epub/gerar_epubs.py --corpus public/livros --saida dist

Para cada obra do catálogo (menos personagens e dicionários) nascem dois
arquivos, ambos DERIVADOS, como os rolos — nunca entram no git:

    dist/epub/<id>.epub     o livro, feito pelo Pandoc a partir do mesmo .md
    dist/baixar/<id>.html   a página que o botão «Baixar EPUB» do app abre:
                            ficha da obra, o botão de download (de verdade,
                            sem espera), o pedido de apoio e, onde a licença
                            deixa, o espaço de anúncio.

O Pandoc recebe o .md quase cru («pandoc obra.md -o obra.epub» já sai bom,
visto pelo Διαφορεύς). Só se tira o que é sintaxe do app e no EPUB viraria
lixo visível: [[wikilink]] (fica o nome) e a âncora de bloco « ^gn-1-1» no fim
da linha (a mesma ANCHOR_RE de src/motor/remarkBlockAnchors.ts).

ANÚNCIO E LICENÇA. Anúncio é uso comercial. Ele só aparece em obra cuja
licença está em LICENCAS_COM_ANUNCIO (domínio público, CC BY, CC BY-SA).
Qualquer outra — NC, ND-NC, LicenseRef-eBooksBrasil (termos de uso não
comercial), licença ausente ou desconhecida — fica sem anúncio. A lista é de
quem PODE, não de quem não pode: licença nova entra sem anúncio até alguém
decidir o contrário.

O id é o do catálogo (eterno), o mesmo do rolo: /baixar/<id>.html e
/epub/<id>.epub não precisam de tabela de conversão.
"""
from __future__ import annotations

import argparse
import html
import json
import os
import re
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import yaml

SITE = 'https://pedraangular.app.br'

LICENCAS_COM_ANUNCIO = {
    'public-domain',
    'CC0-1.0',
    'CC-BY-3.0', 'CC-BY-4.0',
    'CC-BY-SA-3.0', 'CC-BY-SA-4.0',
}

ROTULO_LICENCA = {
    'public-domain': 'Domínio público',
    'CC0-1.0': 'CC0 (domínio público)',
    'CC-BY-3.0': 'CC BY 3.0',
    'CC-BY-4.0': 'CC BY 4.0',
    'CC-BY-SA-3.0': 'CC BY-SA 3.0',
    'CC-BY-SA-4.0': 'CC BY-SA 4.0',
    'CC-BY-NC-4.0': 'CC BY-NC 4.0 (uso não comercial)',
    'CC-BY-NC-ND-4.0': 'CC BY-NC-ND 4.0 (uso não comercial, sem derivações)',
    'LicenseRef-eBooksBrasil': 'eBooksBrasil (uso não comercial)',
}

# ISO 639-3 do front matter -> etiqueta BCP 47 que o leitor de EPUB entende
LINGUA = {
    'por': 'pt-BR', 'grc': 'grc', 'lat': 'la', 'eng': 'en', 'fra': 'fr',
    'deu': 'de', 'ita': 'it', 'spa': 'es', 'heb': 'he', 'hbo': 'hbo',
    'arc': 'arc', 'ara': 'ar', 'syc': 'syc', 'cop': 'cop', 'ell': 'el',
}
NOME_LINGUA = {
    'por': 'Português', 'grc': 'Grego antigo', 'lat': 'Latim', 'eng': 'Inglês',
    'fra': 'Francês', 'deu': 'Alemão', 'ita': 'Italiano', 'spa': 'Espanhol',
    'heb': 'Hebraico', 'hbo': 'Hebraico antigo', 'arc': 'Aramaico',
    'ara': 'Árabe', 'syc': 'Siríaco', 'cop': 'Copta', 'ell': 'Grego',
}

WIKILINK_RE = re.compile(r'\[\[([^\]|]+?)(?:\|([^\]]*))?\]\]')
ANCORA_RE = re.compile(r'[ \t]+\^[A-Za-z0-9][A-Za-z0-9_-]*[ \t]*$', re.M)
FM_RE = re.compile(r'\A---\r?\n(.*?)\r?\n---\r?\n', re.S)


def separar(texto: str) -> tuple[dict, str]:
    m = FM_RE.match(texto)
    if not m:
        return {}, texto
    try:
        meta = yaml.safe_load(m.group(1)) or {}
    except yaml.YAMLError:
        meta = {}
    return (meta if isinstance(meta, dict) else {}), texto


def limpar(texto: str) -> str:
    texto = WIKILINK_RE.sub(lambda m: (m.group(2) or m.group(1)).split('#')[0], texto)
    return ANCORA_RE.sub('', texto)


def lista(v) -> list[str]:
    if v is None or v == '':
        return []
    if isinstance(v, list):
        return [str(x) for x in v if x not in (None, '')]
    return [str(v)]


def plano(v) -> str:
    return WIKILINK_RE.sub(lambda m: m.group(2) or m.group(1), ', '.join(lista(v)))


def pode_anuncio(meta: dict) -> bool:
    return str(meta.get('license') or '').strip() in LICENCAS_COM_ANUNCIO


def gerar_epub(md: Path, destino: Path, meta: dict) -> str | None:
    """Devolve None se deu certo, ou a mensagem de erro do Pandoc."""
    texto = limpar(md.read_text(encoding='utf-8'))
    cmd = ['pandoc', '-f', 'markdown', '-t', 'epub3', '-o', str(destino),
           '-M', f'publisher=Pedra Angular ({SITE})']
    lingua = LINGUA.get(str(meta.get('language') or ''))
    if lingua:
        cmd += ['-M', f'lang={lingua}', '-M', f'language={lingua}']
    if meta.get('urn'):
        cmd += ['-M', f'identifier={meta["urn"]}']
    licenca = str(meta.get('license') or '')
    if licenca:
        cmd += ['-M', f'rights={ROTULO_LICENCA.get(licenca, licenca)}']
    if not meta.get('title'):
        cmd += ['-M', f'title={md.stem}']
    try:
        r = subprocess.run(cmd, input=texto.encode('utf-8'), capture_output=True)
    except FileNotFoundError:
        return 'pandoc não está instalado'
    if r.returncode != 0 or not destino.exists():
        return r.stderr.decode('utf-8', 'replace').strip()[-400:] or 'pandoc falhou'
    return None


def tamanho(n: int) -> str:
    if n >= 1024 * 1024:
        return f'{n / 1024 / 1024:.1f} MB'.replace('.', ',')
    return f'{max(1, round(n / 1024))} KB'


CSS = """
:root{--bg:#0A1220;--ink:#EAE3D3;--accent:#C9A227;--line:rgba(255,255,255,.18);--surface:rgba(255,255,255,.05);--btn-ink:#0A1220}
@media (prefers-color-scheme:light){:root{--bg:#EAE3D3;--ink:#241E14;--accent:#5c4710;--line:rgba(0,0,0,.2);--surface:rgba(0,0,0,.05);--btn-ink:#F5F0E4}}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--ink);font-family:'Atkinson Hyperlegible',Georgia,serif;font-size:1.15rem;line-height:1.55;display:flex;justify-content:center;padding:1rem}
main{width:100%;max-width:40rem}
a{color:var(--ink);text-decoration-color:var(--accent);text-underline-offset:.2em}
a:focus-visible,button:focus-visible{outline:3px solid var(--accent);outline-offset:3px}
.topo{display:flex;gap:.6rem;align-items:center;margin-bottom:1rem;font-size:1rem}
.topo a{text-decoration:none;font-weight:700}
h1{font-size:1.7rem;line-height:1.2;margin:.2rem 0 .3rem}
.autor{font-size:1.2rem;margin:0 0 1rem}
dl{display:grid;grid-template-columns:max-content 1fr;gap:.35rem 1rem;margin:0 0 1.4rem;font-size:1rem}
dt{font-weight:700}dd{margin:0;overflow-wrap:anywhere}
.baixar{display:flex;align-items:center;justify-content:center;gap:.6rem;min-height:3.5rem;padding:.8rem 1.2rem;border-radius:12px;background:var(--accent);color:var(--btn-ink);font-weight:700;font-size:1.25rem;text-decoration:none;text-align:center}
.peso{font-weight:400;font-size:1rem}
.outros{display:flex;flex-wrap:wrap;gap:.6rem;margin:.9rem 0 1.6rem}
.outros+.outros{margin-top:-.8rem}
.outros a{flex:1 1 12rem;min-height:3rem;display:flex;align-items:center;justify-content:center;padding:.5rem .8rem;border:1px solid var(--line);border-radius:10px;background:var(--surface);text-decoration:none;text-align:center}
.apoio{border:2px solid var(--accent);border-radius:12px;padding:1rem 1.2rem;margin:0 0 1.6rem}
.apoio h2{margin:0 0 .4rem;font-size:1.25rem}
.apoio p{margin:.4rem 0}
.apoio .pix{font-family:ui-monospace,Consolas,monospace;overflow-wrap:anywhere}
.anuncio{border-top:1px solid var(--line);padding-top:.6rem;margin:0 0 1.6rem;min-height:6rem}
.anuncio .rotulo{font-size:.85rem;margin:0 0 .3rem}
footer{font-size:.95rem;border-top:1px solid var(--line);padding-top:.8rem}
"""


def pagina(entrada: dict, meta: dict, epub_bytes: int | None, apoio: dict, md_bytes: int) -> str:
    e = html.escape
    oid = entrada['id']
    titulo = plano(meta.get('title')) or entrada.get('titulo') or oid
    autor = plano(meta.get('author')) or (entrada.get('autor') if entrada.get('autor') not in (None, '—') else '')
    linhas = []
    for rot, chave in [('Subtítulo', 'subtitle'), ('Título original', 'original_title'),
                       ('Tradução', 'translator'), ('Edição de base', 'base_edition'),
                       ('Ano do original', 'year_original'), ('Editora', 'publisher')]:
        v = plano(meta.get(chave))
        if v:
            linhas.append((rot, v))
    lingua = str(meta.get('language') or '')
    if lingua:
        linhas.append(('Língua', NOME_LINGUA.get(lingua, lingua)))
    licenca = str(meta.get('license') or '')
    if licenca:
        linhas.append(('Licença', ROTULO_LICENCA.get(licenca, licenca)))
    if meta.get('source'):
        linhas.append(('Fonte', plano(meta.get('source'))))
    ficha = ''.join(f'<dt>{e(r)}</dt><dd>{e(v)}</dd>' for r, v in linhas)

    app = f'/#/livro/{e(oid)}'
    if epub_bytes:
        botao = (f'<a class="baixar" href="/epub/{e(oid)}.epub" download="{e(oid)}.epub" '
                 f'type="application/epub+zip">Baixar EPUB <span class="peso">({tamanho(epub_bytes)})</span></a>')
    else:
        botao = ('<p>O EPUB desta obra ainda não pôde ser gerado. '
                 'Ela continua inteira para ler no app ou na versão sem app, logo abaixo.</p>')

    # ---- apoio, estilo Wikipédia: pede, não trava ----
    formas = []
    if apoio.get('pix'):
        formas.append(f'<p>Pix: <span class="pix">{e(apoio["pix"])}</span></p>')
    if apoio.get('apoiase'):
        formas.append(f'<p><a href="{e(apoio["apoiase"])}" rel="noopener">Apoie pelo Apoia.se</a></p>')
    if not formas:
        formas.append('<p>As formas de apoiar estão chegando.</p>')
    if apoio.get('contato'):
        c = e(apoio['contato'])
        formas.append(f'<p>Contato: <a href="mailto:{c}">{c}</a></p>')
    caixa_apoio = (
        '<section class="apoio" aria-labelledby="apoio-t"><h2 id="apoio-t">O Pedra Angular é voluntário</h2>'
        '<p>Todo o acervo é gratuito e vai continuar assim. Se este livro foi útil, '
        'ajude a manter o projeto de pé.</p>' + ''.join(formas) + '</section>')

    # ---- anúncio: só com licença comercial E AdSense configurado ----
    ads = apoio.get('adsense') or {}
    cabeca_ads = anuncio = ''
    if pode_anuncio(meta) and ads.get('client') and ads.get('slot'):
        c, s = e(ads['client']), e(ads['slot'])
        cabeca_ads = (f'<script async src="https://pagead2.googlesyndication.com/pagead/js/'
                      f'adsbygoogle.js?client={c}" crossorigin="anonymous"></script>')
        anuncio = (
            '<aside class="anuncio" aria-label="Publicidade"><p class="rotulo">Publicidade</p>'
            f'<ins class="adsbygoogle" style="display:block" data-ad-client="{c}" data-ad-slot="{s}" '
            'data-ad-format="auto" data-full-width-responsive="true"></ins>'
            '<script>(adsbygoogle=window.adsbygoogle||[]).push({});</script></aside>')

    lang = 'pt-BR'  # a página fala português; a obra pode ser de outra língua
    desc = f'Baixe {titulo}' + (f', de {autor},' if autor else '') + ' em EPUB, grátis, no Pedra Angular.'
    return f'''<!DOCTYPE html>
<html lang="{lang}">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>Baixar {e(titulo)} (EPUB) · Pedra Angular</title>
<meta name="description" content="{e(desc)}">
<link rel="canonical" href="{SITE}/baixar/{e(oid)}.html">
{cabeca_ads}
<style>{CSS}</style>
</head>
<body>
<main>
<nav class="topo" aria-label="Pedra Angular"><a href="/">Φ Pedra Angular</a></nav>
<h1>{e(titulo)}</h1>
{f'<p class="autor">{e(autor)}</p>' if autor else ''}
<dl>{ficha}</dl>
{botao}
<div class="outros"><a href="/livros/{e(entrada['arquivo'])}" download>Baixar em Markdown (.md) <span class="peso">&nbsp;({tamanho(md_bytes)})</span></a></div>
<div class="outros">
<a href="{app}">Ler no app</a>
<a href="/rolo/{e(oid)}.html">Ler sem o app</a>
</div>
{caixa_apoio}
{anuncio}
<footer><p>O EPUB abre no Kindle (envie pelo «Send to Kindle»), no Google Play Livros, no Apple Livros e em leitores como o Lithium e o Calibre.
Feito automaticamente a partir do mesmo texto que está no app.</p></footer>
</main>
</body>
</html>
'''


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--corpus', default='public/livros')
    ap.add_argument('--saida', default='dist')
    ap.add_argument('--apoio', default=str(Path(__file__).with_name('apoio.json')))
    ap.add_argument('--jobs', type=int, default=os.cpu_count() or 2)
    ap.add_argument('--so', nargs='*', help='só estes ids (teste)')
    ap.add_argument('--sem-epub', action='store_true', help='só as páginas (reusa EPUBs que já existam)')
    a = ap.parse_args()

    corpus = Path(a.corpus)
    catalogo = json.loads((corpus / 'catalogo.json').read_text(encoding='utf-8'))['livros']
    apoio = json.loads(Path(a.apoio).read_text(encoding='utf-8'))
    dir_epub = Path(a.saida) / 'epub'
    dir_pag = Path(a.saida) / 'baixar'
    dir_epub.mkdir(parents=True, exist_ok=True)
    dir_pag.mkdir(parents=True, exist_ok=True)

    obras = [l for l in catalogo
             if l.get('arquivo', '').endswith('.md') and not l.get('dicionario')
             and l.get('autor') != 'Personagem' and (not a.so or l['id'] in a.so)]

    def uma(entrada: dict):
        md = corpus / entrada['arquivo']
        if not md.exists():
            return entrada['id'], 'arquivo não encontrado', False
        meta, _ = separar(md.read_text(encoding='utf-8'))
        destino = dir_epub / f"{entrada['id']}.epub"
        erro = None
        if not (a.sem_epub and destino.exists()):
            erro = gerar_epub(md, destino, meta)
        n = destino.stat().st_size if destino.exists() and not erro else None
        (dir_pag / f"{entrada['id']}.html").write_text(pagina(entrada, meta, n, apoio, md.stat().st_size), encoding='utf-8')
        return entrada['id'], erro, pode_anuncio(meta)

    t0 = time.time()
    with ThreadPoolExecutor(max_workers=a.jobs) as ex:
        res = list(ex.map(uma, obras))
    falhas = [(i, err) for i, err, _ in res if err]
    com_anuncio = sum(1 for _, err, ok in res if ok)
    for i, err in falhas:
        print(f'  sem EPUB: {i}: {err}', file=sys.stderr)
    print(f'EPUBs: {len(res) - len(falhas)} de {len(res)} em {time.time() - t0:.0f}s · '
          f'páginas de download: {len(res)} · podem levar anúncio: {com_anuncio}')
    return 0


if __name__ == '__main__':
    sys.exit(main())

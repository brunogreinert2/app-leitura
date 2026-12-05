#!/usr/bin/env node
/**
 * ESPALHAR OS DICIONÁRIOS no app (NORMAS N56: fonte única, cópia carimbada).
 *
 * A fonte é a pasta dos dicionários convertidos (no notebook,
 * C:\Claude\dicionarios-grego e C:\Claude\dicionarios-latim): um .md por
 * letra, cada verbete aberto por `## lema`, e um `_indice.json` que liga o
 * lema sem acentos à letra. public/dicionarios/ é CÓPIA: não se edita à mão.
 * Corrigiu um verbete? Corrija na fonte e rode de novo:
 *
 *   node scripts/dicionarios/espalhar.mjs <dicionarios-grego> <dicionarios-latim>
 *
 * Fora de public/livros de propósito: o portão do acervo e o cache do rolo
 * não os veem, e o deploy não paga por eles. Mas são servidos e guardados
 * para leitura offline como os livros (vite.config: globPatterns).
 *
 * A tabela de formas (forma flexionada → lema, do Wiktionary) sai em JSON
 * por letra inicial, só forma → lema(s), sem a análise: é o que a busca usa,
 * e cada arquivo precisa caber no limite do precache.
 */
import fs from 'node:fs'
import path from 'node:path'
import zlib from 'node:zlib'

const [, , fonteGrego, fonteLatim] = process.argv
if (!fonteGrego || !fonteLatim) {
  console.error('uso: node scripts/dicionarios/espalhar.mjs <dicionarios-grego> <dicionarios-latim>')
  process.exit(1)
}
const raiz = path.resolve(path.dirname(new URL(import.meta.url).pathname.replace(/^\/([A-Za-z]:)/, '$1')), '../..')
const destino = path.join(raiz, 'public', 'dicionarios')

/** Os mesmos créditos do LEIA.md da fonte. A ordem é a da prateleira. */
const DICIONARIOS = [
  {
    id: 'middle-liddell', lingua: 'grc', pasta: 'middle-liddell', fonte: fonteGrego,
    titulo: 'Middle Liddell', subtitulo: 'An Intermediate Greek-English Lexicon (Liddell & Scott, 1889)',
    autor: 'Liddell & Scott',
    licenca: 'CC BY-SA 3.0 US',
    credito: 'Text provided by Perseus Digital Library, with funding from The Annenberg CPB/Project. Original version available for viewing and download at http://www.perseus.tufts.edu/hopper/.',
    origem: 'https://github.com/blinskey/middle-liddell',
  },
  {
    id: 'lsj', lingua: 'grc', pasta: 'lsj', fonte: fonteGrego,
    titulo: 'LSJ', subtitulo: 'A Greek-English Lexicon (Liddell, Scott, Jones, 9ª ed., 1940)',
    autor: 'Liddell, Scott & Jones',
    licenca: 'CC BY-SA 4.0',
    credito: 'Perseus Digital Library (http://www.perseus.tufts.edu/). Correções são oferecidas ao Perseus.',
    origem: 'https://github.com/PerseusDL/lexica',
  },
  {
    id: 'abbott-smith', lingua: 'grc', pasta: 'abbott-smith', fonte: fonteGrego,
    titulo: 'Abbott-Smith', subtitulo: 'A Manual Greek Lexicon of the New Testament (1922)',
    autor: 'G. Abbott-Smith',
    licenca: 'Domínio público',
    credito: 'Edição digital de translatable-exegetical-tools (2024).',
    origem: 'https://github.com/translatable-exegetical-tools/Abbott-Smith',
  },
  {
    id: 'wiktionary-grc', lingua: 'grc', pasta: 'wiktionary', fonte: fonteGrego,
    titulo: 'Wiktionary (grego antigo)', subtitulo: 'Seção de grego antigo do Wiktionary em inglês, via kaikki.org',
    autor: 'Editores do Wiktionary',
    licenca: 'CC BY-SA 4.0 e GFDL',
    credito: 'Editores do Wiktionary (https://en.wiktionary.org/), extraído por kaikki.org.',
    origem: 'https://en.wiktionary.org/',
  },
  {
    id: 'wiktionary-la', lingua: 'la', pasta: 'wiktionary', fonte: fonteLatim,
    titulo: 'Wiktionary (latim)', subtitulo: 'Seção de latim do Wiktionary em inglês, via kaikki.org',
    autor: 'Editores do Wiktionary',
    licenca: 'CC BY-SA 4.0 e GFDL',
    credito: 'Editores do Wiktionary (https://en.wiktionary.org/), extraído por kaikki.org.',
    origem: 'https://en.wiktionary.org/',
  },
]

/** A mesma chave dos conversores (strip_accents): sem diacrítico, minúscula. */
function chave(s) {
  return s.normalize('NFD').replace(/\p{Mn}/gu, '').toLowerCase()
}

const LIMITE = 7.5 * 1024 * 1024 // abaixo dos 8 MiB do precache (vite.config)

fs.rmSync(destino, { recursive: true, force: true })
fs.mkdirSync(destino, { recursive: true })

const catalogo = []
for (const d of DICIONARIOS) {
  const de = path.join(d.fonte, d.pasta)
  const para = path.join(destino, d.lingua, d.id)
  fs.mkdirSync(para, { recursive: true })
  const letras = []
  for (const nome of fs.readdirSync(de).sort()) {
    if (!nome.endsWith('.md') && nome !== '_indice.json') continue
    const tam = fs.statSync(path.join(de, nome)).size
    if (tam > LIMITE) throw new Error(`${d.id}/${nome} tem ${tam} bytes, passa do limite do precache`)
    fs.copyFileSync(path.join(de, nome), path.join(para, nome))
    if (nome.endsWith('.md')) letras.push(nome.slice(0, -3))
  }
  const indice = JSON.parse(fs.readFileSync(path.join(de, '_indice.json'), 'utf8'))
  const { fonte, pasta, ...publico } = d
  catalogo.push({ ...publico, verbetes: Object.keys(indice).length, letras })
  console.log(`${d.id}: ${Object.keys(indice).length} lemas, ${letras.length} arquivos`)
}

for (const [lingua, fonte] of [['grc', fonteGrego], ['la', fonteLatim]]) {
  const tsv = zlib.gunzipSync(fs.readFileSync(path.join(fonte, 'wiktionary', 'formas.tsv.gz'))).toString('utf8')
  const porLetra = new Map()
  let n = 0
  for (const linha of tsv.split('\n').slice(1)) {
    const [forma, lema] = linha.split('\t')
    if (!forma || !lema || /\s/.test(forma)) continue
    const f = chave(forma)
    const l = chave(lema)
    if (!f || f === l) continue
    let letra = f[0] === 'ς' ? 'σ' : f[0]
    if (!/\p{L}/u.test(letra)) continue
    if (!porLetra.has(letra)) porLetra.set(letra, new Map())
    const mapa = porLetra.get(letra)
    if (!mapa.has(f)) mapa.set(f, new Set())
    if (!mapa.get(f).has(l)) { mapa.get(f).add(l); n++ }
  }
  const pasta = path.join(destino, lingua, 'formas')
  fs.mkdirSync(pasta, { recursive: true })
  const letras = []
  // Letra grande (ε, α, π…) se reparte pelas duas primeiras letras: o
  // celular fraco abre um JSON de 300 KB na hora, um de 7 MB não.
  const gravar = (nome, entradas) => {
    const obj = {}
    for (const [f, ls] of entradas) obj[f] = [...ls].sort()
    const texto = JSON.stringify(obj)
    if (Buffer.byteLength(texto) > LIMITE) throw new Error(`formas ${lingua}/${nome} passa do limite do precache`)
    fs.writeFileSync(path.join(pasta, `${nome}.json`), texto)
    letras.push(nome)
  }
  for (const [letra, mapa] of [...porLetra].sort()) {
    const entradas = [...mapa].sort()
    if (entradas.length < 20000) { gravar(letra, entradas); continue }
    const porPar = new Map()
    for (const e of entradas) {
      const par = [...e[0]].slice(0, 2).join('')
      if (!porPar.has(par)) porPar.set(par, [])
      porPar.get(par).push(e)
    }
    for (const [par, es] of porPar) gravar(par, es)
  }
  catalogo.push({ formas: lingua, letras, ligacoes: n })
  console.log(`formas ${lingua}: ${n} ligações forma → lema em ${letras.length} arquivos`)
}

const formas = Object.fromEntries(catalogo.filter((c) => c.formas).map((c) => [c.formas, c.letras]))
fs.writeFileSync(
  path.join(destino, 'catalogo.json'),
  JSON.stringify({
    aviso: 'CÓPIA gerada por scripts/dicionarios/espalhar.mjs. Não editar: corrigir na fonte e espalhar de novo.',
    gerado: new Date().toISOString().slice(0, 10),
    dicionarios: catalogo.filter((c) => !c.formas),
    formas,
  }, null, 1) + '\n',
)
fs.writeFileSync(
  path.join(destino, 'LEIA.md'),
  `# Dicionários (cópia)\n\nGerado por \`scripts/dicionarios/espalhar.mjs\` em ${new Date().toISOString().slice(0, 10)}.\n` +
  'Não editar aqui: a fonte é C:\\Claude\\dicionarios-grego e C:\\Claude\\dicionarios-latim (NORMAS N56).\n' +
  'Fontes e licenças: catalogo.json, e a ficha de cada dicionário no app.\n',
)
console.log('pronto:', destino)

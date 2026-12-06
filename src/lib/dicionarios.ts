/**
 * DICIONÁRIOS: consulta aos léxicos de public/dicionarios/ (cópia gerada por
 * scripts/dicionarios/espalhar.mjs; a fonte mora fora do app).
 *
 * Moram FORA de public/livros: não são obras do acervo, o portão e o rolo não
 * os veem. Mas o service worker os guarda como guarda os livros (globPatterns
 * do vite.config), então valem offline depois da primeira visita.
 *
 * O formato é o dos conversores: um .md por letra inicial, cada verbete aberto
 * por `## lema`; `_indice.json` liga a CHAVE (lema sem diacrítico, minúsculo)
 * às letras onde ela aparece. A tabela de formas (Wiktionary) liga a forma
 * flexionada, pela mesma chave, aos lemas — é ela que acha ἀνδρός em ἀνήρ.
 */

export type LinguaDicionario = 'grc' | 'la'

export interface Dicionario {
  id: string
  lingua: LinguaDicionario
  titulo: string
  subtitulo: string
  autor: string
  licenca: string
  credito: string
  origem: string
  verbetes: number
  letras: string[]
}

export interface CatalogoDicionarios {
  gerado: string
  dicionarios: Dicionario[]
  /** Por língua, os nomes dos arquivos da tabela de formas (letra ou par de letras). */
  formas: Record<LinguaDicionario, string[]>
}

const BASE = `${import.meta.env.BASE_URL}dicionarios/`

async function json<T>(caminho: string): Promise<T> {
  const r = await fetch(BASE + caminho)
  if (!r.ok) throw new Error(`HTTP ${r.status} em ${caminho}`)
  return r.json() as Promise<T>
}

let catalogo: Promise<CatalogoDicionarios> | null = null
export function carregarCatalogoDicionarios(): Promise<CatalogoDicionarios> {
  catalogo ??= json<CatalogoDicionarios>('catalogo.json').catch((e) => {
    catalogo = null
    throw e
  })
  return catalogo
}

/** A mesma chave dos conversores: sem acento, espírito, iota subscrito ou mácron; minúscula. */
export function chaveDoLema(texto: string): string {
  return texto.normalize('NFD').replace(/\p{Mn}/gu, '').toLowerCase()
}

/**
 * Limpa o que a pessoa digitou ou tocou: tira pontuação e espaço, e no grego
 * põe o sigma final onde ele cabe (quem digita num teclado sem ς escreve σ).
 */
export function chaveDaBusca(texto: string, lingua: LinguaDicionario): string {
  let k = chaveDoLema(texto.trim()).replace(/[^\p{L}]/gu, '')
  if (lingua === 'grc') k = k.replace(/σ$/u, 'ς').replace(/ς(?=\p{L})/gu, 'σ')
  return k
}

/** Variantes de grafia latina: i/j e u/v valem igual (a tabela não iguala). */
function variantes(k: string, lingua: LinguaDicionario): string[] {
  if (lingua !== 'la') return [k]
  const vs = new Set([k, k.replace(/j/g, 'i'), k.replace(/v/g, 'u'), k.replace(/j/g, 'i').replace(/v/g, 'u')])
  return [...vs]
}

type Indice = Record<string, string[]>
const indices = new Map<string, Promise<Indice>>()
export function carregarIndice(d: Dicionario): Promise<Indice> {
  let p = indices.get(d.id)
  if (!p) {
    p = json<Indice>(`${d.lingua}/${d.id}/_indice.json`).catch((e) => {
      indices.delete(d.id)
      throw e
    })
    indices.set(d.id, p)
  }
  return p
}

/** Chaves do índice em ordem, para a lista de lemas que começam pelo digitado. */
const ordenadas = new Map<string, Promise<string[]>>()
function chavesOrdenadas(d: Dicionario): Promise<string[]> {
  let p = ordenadas.get(d.id)
  if (!p) {
    p = carregarIndice(d).then((i) => Object.keys(i).sort())
    ordenadas.set(d.id, p)
  }
  return p
}

const tabelas = new Map<string, Promise<Indice>>()
function tabelaDeFormas(lingua: LinguaDicionario, arquivo: string): Promise<Indice> {
  const nome = `${lingua}/formas/${arquivo}`
  let p = tabelas.get(nome)
  if (!p) {
    p = json<Indice>(`${nome}.json`).catch(() => ({}))
    tabelas.set(nome, p)
  }
  return p
}

/** Lemas (chaves) dos quais `k` é forma flexionada, pela tabela do Wiktionary. */
async function lemasDaForma(k: string, lingua: LinguaDicionario, cat: CatalogoDicionarios): Promise<string[]> {
  const arquivos = cat.formas[lingua] ?? []
  const letras = [...k]
  const par = letras.slice(0, 2).join('')
  const primeira = letras[0] === 'ς' ? 'σ' : letras[0]
  const arquivo = arquivos.includes(par) ? par : arquivos.includes(primeira) ? primeira : null
  if (!arquivo) return []
  return (await tabelaDeFormas(lingua, arquivo))[k] ?? []
}

export interface ResultadoBusca {
  /** Lemas que casam exatamente com o digitado (como lema ou como forma). */
  exatos: { chave: string; porForma: boolean }[]
  /** Lemas do dicionário aberto que começam pelo digitado. */
  comecam: string[]
}

/**
 * Busca no dicionário `d`: primeiro o lema exato; depois a tabela de formas
 * (ἀνδρός → ἀνήρ); por fim, a lista dos lemas que começam pelo digitado.
 */
export async function buscar(texto: string, d: Dicionario, todos: Dicionario[]): Promise<ResultadoBusca> {
  const cat = await carregarCatalogoDicionarios()
  const k = chaveDaBusca(texto, d.lingua)
  if (!k) return { exatos: [], comecam: [] }
  const mesmos = todos.filter((x) => x.lingua === d.lingua)
  const indicesDaLingua = await Promise.all(mesmos.map(carregarIndice))
  const existe = (c: string) => indicesDaLingua.some((i) => c in i)

  const exatos: ResultadoBusca['exatos'] = []
  const visto = new Set<string>()
  for (const v of variantes(k, d.lingua)) {
    if (existe(v) && !visto.has(v)) {
      visto.add(v)
      exatos.push({ chave: v, porForma: false })
    }
    for (const l of await lemasDaForma(v, d.lingua, cat)) {
      if (existe(l) && !visto.has(l)) {
        visto.add(l)
        exatos.push({ chave: l, porForma: true })
      }
    }
  }

  // O que o dicionário ABERTO tem vem primeiro: é o que abre sozinho. Sem
  // isto, ἀνδρός abria «Ἄνδρος» (a ilha, só no Wiktionary) no Middle Liddell,
  // que dizia «não está aqui» com ἀνήρ logo ao lado.
  const doAberto = await carregarIndice(d)
  exatos.sort((a, b) => Number(b.chave in doAberto) - Number(a.chave in doAberto))

  const chaves = await chavesOrdenadas(d)
  let lo = 0
  let hi = chaves.length
  while (lo < hi) {
    const m = (lo + hi) >> 1
    if (chaves[m] < k) lo = m + 1
    else hi = m
  }
  const comecam: string[] = []
  for (let i = lo; i < chaves.length && comecam.length < 60 && chaves[i].startsWith(k); i++) {
    if (!visto.has(chaves[i])) comecam.push(chaves[i])
  }
  return { exatos, comecam }
}

/** Um verbete: o lema como o dicionário o escreve e o corpo em Markdown. */
export interface Verbete {
  lema: string
  corpo: string
}

const letrasCarregadas = new Map<string, Promise<Map<string, Verbete[]>>>()
function carregarLetra(d: Dicionario, letra: string): Promise<Map<string, Verbete[]>> {
  const nome = `${d.lingua}/${d.id}/${letra}`
  let p = letrasCarregadas.get(nome)
  if (!p) {
    p = fetch(`${BASE}${nome}.md`)
      .then((r) => {
        if (!r.ok) throw new Error(`HTTP ${r.status} em ${nome}.md`)
        return r.text()
      })
      .then((texto) => {
        const mapa = new Map<string, Verbete[]>()
        for (const bloco of texto.split(/^## /m).slice(1)) {
          const quebra = bloco.indexOf('\n')
          const lema = (quebra === -1 ? bloco : bloco.slice(0, quebra)).trim()
          const corpo = quebra === -1 ? '' : bloco.slice(quebra + 1).trim()
          // "ἄατος (1)", "ἄατος (2)": homônimos numerados ficam juntos
          const k = chaveDoLema(lema.replace(/\s*\(\d+\)$/, ''))
          if (!mapa.has(k)) mapa.set(k, [])
          mapa.get(k)!.push({ lema, corpo })
        }
        return mapa
      })
      .catch((e) => {
        letrasCarregadas.delete(nome)
        throw e
      })
    letrasCarregadas.set(nome, p)
  }
  return p
}

/** Os verbetes de `chave` no dicionário `d` (vazio se ele não a tem). */
export async function verbetes(d: Dicionario, chave: string): Promise<Verbete[]> {
  const indice = await carregarIndice(d)
  const letras = indice[chave]
  if (!letras) return []
  const achados: Verbete[] = []
  for (const letra of letras) {
    achados.push(...((await carregarLetra(d, letra)).get(chave) ?? []))
  }
  return achados
}

/** Quais dicionários da mesma língua têm a chave: para o "também em". */
export async function ondeHa(chave: string, lingua: LinguaDicionario, todos: Dicionario[]): Promise<Dicionario[]> {
  const mesmos = todos.filter((x) => x.lingua === lingua)
  const indices = await Promise.all(mesmos.map(carregarIndice))
  return mesmos.filter((_, i) => chave in indices[i])
}

/** Página do Wiktionary da palavra (a licença pede o link para cada uma). */
export function linkWiktionary(lema: string, lingua: LinguaDicionario): string {
  const palavra = lema.replace(/\s*\(\d+\)$/, '')
  return `https://en.wiktionary.org/wiki/${encodeURIComponent(palavra)}#${lingua === 'grc' ? 'Ancient_Greek' : 'Latin'}`
}

/**
 * Como o dicionário ESCREVE cada chave (ἀνήρ, e não ανηρ): a lista de lemas
 * mostra a palavra com acento. Chave que o dicionário não tem fica como está.
 */
export async function rotulos(d: Dicionario, todos: Dicionario[], chaves: string[]): Promise<Record<string, string>> {
  // O aberto primeiro; o que só outro dicionário da língua tem, escrito como ele
  const ordem = [d, ...todos.filter((x) => x.lingua === d.lingua && x.id !== d.id)]
  const saida: Record<string, string> = {}
  for (const c of chaves) {
    for (const x of ordem) {
      const letras = (await carregarIndice(x))[c]
      if (!letras) continue
      const vs = (await carregarLetra(x, letras[0])).get(c)
      if (vs?.length) {
        saida[c] = vs[0].lema.replace(/\s*\(\d+\)$/, '')
        break
      }
    }
  }
  return saida
}

/** Uma linha da lista de folhear: a chave e o lema como o dicionário o escreve. */
export interface Entrada {
  chave: string
  lema: string
}

/**
 * FOLHEAR: os lemas de uma letra na ordem do próprio dicionário (a do
 * arquivo), sem repetir os homônimos numerados.
 */
export async function entradasDaLetra(d: Dicionario, letra: string): Promise<Entrada[]> {
  const mapa = await carregarLetra(d, letra)
  return [...mapa].map(([chave, vs]) => ({ chave, lema: vs[0].lema.replace(/\s*\(\d+\)$/, '') }))
}

/** O grupo de folhear de uma chave: as duas primeiras letras (αβ…, ca…). */
export function grupoDa(chave: string): string {
  const [a, b] = [...chave]
  // Lema de lacuna (LSJ: «α<…», «[ια]…»): fica no grupo da letra sozinha
  return b && /\p{L}/u.test(b) ? a + b : a ?? ''
}

/**
 * O sumário do dicionário: cada letra e, dentro dela, os grupos de duas
 * letras, contados do índice (que já vem para a busca; nenhum .md é lido).
 */
export async function sumarioDoDicionario(
  d: Dicionario,
): Promise<{ letra: string; grupos: { grupo: string; n: number }[]; n: number }[]> {
  const indice = await carregarIndice(d)
  const porLetra = new Map<string, Map<string, number>>()
  for (const l of d.letras) porLetra.set(l, new Map())
  for (const [chave, letras] of Object.entries(indice)) {
    for (const l of letras) {
      const grupos = porLetra.get(l)
      if (!grupos) continue
      const g = grupoDa(chave)
      grupos.set(g, (grupos.get(g) ?? 0) + 1)
    }
  }
  return d.letras.map((letra) => {
    const grupos = [...(porLetra.get(letra) ?? [])]
      .sort((a, b) => a[0].localeCompare(b[0]))
      .map(([grupo, n]) => ({ grupo, n }))
    return { letra, grupos, n: grupos.reduce((s, g) => s + g.n, 0) }
  })
}

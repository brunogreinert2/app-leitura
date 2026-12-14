import { useRef, useState } from 'react'
import { useDialogoAcessivel } from '../lib/useDialogoAcessivel'
import type { Catalog as CatalogData, CatalogEntry } from '../types'
import type { ParsedBook } from '../lib/markdown'
import { roloUrl } from '../lib/rolo'
import { comoCitar } from '../lib/citacao'
import { useT, useIdiomaAtual } from './idiomaContext'
import { rotuloDaPasta, type Tradutor, type Idioma } from '../lib/i18n'
import type { Persistencia } from '../lib/usePersistencia'

/**
 * Campos conhecidos do YAML do corpus, na ordem em que aparecem na ficha.
 * A chave do YAML é a mesma em qualquer idioma (é o formato do arquivo); só
 * o rótulo mostrado ao leitor é traduzido. Campo fora desta lista aparece
 * com o próprio nome cru do YAML — de propósito, para nada sumir da ficha.
 */
const META_LABELS = [
  'title', 'subtitle', 'original_title', 'author', 'translator', 'translation',
  'editor', 'base_edition', 'cite_in', 'dk', 'year_original', 'publisher', 'publication_year',
  'language', 'area', 'era', 'born', 'died', 'nationality', 'source', 'tags',
  'coautoria', 'status', 'type', 'project',
  // identidade e proveniência (esquema do acervo, Saneamento 2026-09-29)
  'urn_work', 'urn', 'license', 'source_repo', 'source_file', 'source_commit',
  'pa_exclusive', 'reference_system', 'abbrev', 'colophon',
  // texto jurídico (ALICERCES, NORMAS N84, 2026-11-13)
  'text_version', 'accessed',
] as const

function formatValue(value: unknown): string | null {
  if (value === null || value === undefined || value === '') return null
  if (Array.isArray(value)) {
    const items = value.map((v) => formatValue(v)).filter(Boolean)
    return items.length ? items.join(', ') : null
  }
  // [[Platão]] no YAML vira só o nome
  return String(value).replace(/\[\[([^\][|]+)(?:\|[^\][]*)?\]\]/g, '$1').trim() || null
}

function formatBytes(bytes: number): string {
  if (bytes >= 1024 * 1024) return `${(bytes / (1024 * 1024)).toFixed(1).replace('.', ',')} MB`
  return `${Math.max(1, Math.round(bytes / 1024))} KB`
}

/**
 * Ficha do acervo: o mesmo gesto que abre o YAML de uma obra, um nível acima.
 * Tudo contado do catálogo já carregado — nenhum número escrito à mão, para
 * não envelhecer em silêncio quando o acervo crescer.
 */
function linhasDoAcervo(
  catalog: CatalogData | null | undefined,
  t: Tradutor,
  idioma: Idioma,
  persistencia: Persistencia,
): [string, string][] {
  if (!catalog) return [[t('biblioteca'), t('detalhes.carregando')]]
  const livros = catalog.livros
  const proprios = livros.filter((l) => l.local)
  const personagens = livros.filter((l) => l.autor === 'Personagem')
  const dicionarios = livros.filter((l) => l.dicionario)
  const doCorpus = livros.filter((l) => !l.local && !l.dicionario && l.autor !== 'Personagem')

  const porAcervo = new Map<string, number>()
  for (const l of doCorpus) {
    const raiz = l.arquivo.split('/')[0]
    // obra solta na raiz de livros/ não forma um acervo
    porAcervo.set(
      raiz.endsWith('.md') ? 'Geral' : raiz,
      (porAcervo.get(raiz.endsWith('.md') ? 'Geral' : raiz) ?? 0) + 1,
    )
  }

  const linhas: [string, string][] = [
    [t('detalhes.obrasNoAcervo'), String(doCorpus.length + personagens.length)],
  ]
  for (const [nome, n] of [...porAcervo].sort((a, b) => b[1] - a[1])) {
    linhas.push([rotuloDaPasta(idioma, nome), String(n)])
  }
  if (personagens.length) linhas.push([t('detalhes.personagens'), String(personagens.length)])
  if (dicionarios.length) linhas.push([t('detalhes.dicionarios'), String(dicionarios.length)])
  linhas.push([t('detalhes.seusTextos'), proprios.length ? String(proprios.length) : t('detalhes.nenhumAinda')])
  // O estado do armazenamento fica À VISTA de propósito. "Melhor esforço"
  // significa que o navegador pode apagar os textos do usuário sem avisar, e
  // isso é informação que o dono dos textos precisa ter ANTES de perdê-los —
  // não depois, num console que ele nunca vai abrir.
  linhas.push([
    t('detalhes.armazenamento'),
    t(
      persistencia === 'protegido'
        ? 'detalhes.armazenamentoProtegido'
        : persistencia === 'melhor-esforco'
          ? 'detalhes.armazenamentoFragil'
          : persistencia === 'verificando'
            ? 'detalhes.carregando'
            : 'detalhes.armazenamentoDesconhecido',
    ),
  ])
  linhas.push([t('detalhes.leitura'), t('detalhes.offline')])
  linhas.push([t('detalhes.textoFonte'), t('detalhes.dominioPublico')])
  return linhas
}

interface Props {
  open: boolean
  onClose: () => void
  /** null na tela da biblioteca: a ficha passa a ser a do acervo inteiro. */
  entry: CatalogEntry | null
  parsed: ParsedBook | null
  /** Usado só no modo acervo, para contar o que existe. */
  catalog?: CatalogData | null
  /** Só no modo acervo: estado do armazenamento durável. */
  persistencia?: Persistencia
}

/** Ficha do arquivo: os campos do YAML (que nunca aparecem no texto). */
export function DetailsDialog({ open, onClose, entry, parsed, catalog, persistencia = 'verificando' }: Props) {
  const t = useT()
  const caixaRef = useRef<HTMLDivElement>(null)
  useDialogoAcessivel(open, onClose, caixaRef)
  const { idioma } = useIdiomaAtual()
  const [copied, setCopied] = useState<'app' | 'rolo' | 'citacao' | 'bibtex' | null>(null)
  if (!open) return null

  const copiar = (texto: string, qual: 'app' | 'rolo' | 'citacao' | 'bibtex') => {
    navigator.clipboard.writeText(texto).then(() => {
      setCopied(qual)
      window.setTimeout(() => setCopied(null), 2000)
    })
  }

  // ---- modo acervo: sem obra aberta, a ficha é a do site ----
  if (!entry) {
    const rolo = `${window.location.origin}/rolo/`
    return (
      <>
        <div className="sidebar-backdrop" onClick={onClose} aria-hidden="true" />
        <div className="copy-dialog details-dialog" role="dialog" aria-modal="true" aria-label={t('detalhes.acervo')} ref={caixaRef}>
          <div className="dialog-topo">
            <h2>{t('detalhes.acervo')}</h2>
            <button className="dialog-fechar" onClick={onClose} aria-label={t('aparencia.fechar')}>
              <span aria-hidden="true">Χ</span>
            </button>
          </div>
          <dl className="details-list">
            {linhasDoAcervo(catalog, t, idioma, persistencia).map(([label, value]) => (
              <div key={label} className="details-row">
                <dt>{label}</dt>
                <dd>{value}</dd>
              </div>
            ))}
          </dl>
          {/* O mesmo par de links da ficha de uma obra, um nível acima: o de
              cima abre o app; o de baixo é a via estática que uma IA consegue
              ler ao buscar a URL. */}
          <button className="wikilink-box-open" onClick={() => copiar(window.location.origin, 'app')}>
            {t(copied === 'app' ? 'detalhes.copiado' : 'detalhes.copiarLinkApp')}
          </button>
          <button className="wikilink-box-open" onClick={() => copiar(rolo, 'rolo')}>
            {t(copied === 'rolo' ? 'detalhes.copiado' : 'detalhes.copiarLinkAcervoIA')}
          </button>
          {/* Saiba mais (2026-09-30): quem recebe uma atualização quer saber o que
              entrou — o Diário do Pórtico é o "commit para humanos". Abre fora do
              app (nova aba): no app instalado não há barra de voltar. */}
          <nav className="detalhes-saiba-mais" aria-label={t('detalhes.saibaMais')} style={{ marginBottom: '0.75rem' }}>
            {([
              ['/portico/diario.html', 'detalhes.novidades'],
              ['/portico/', 'detalhes.saibaMais'],
              ['/portico/nota-editorial.html', 'detalhes.notaEditorial'],
              ['/rolo/', 'detalhes.semApp'],
            ] as const).map(([href, chave]) => (
              <a key={href} className="wikilink-box-open" href={href} target="_blank" rel="noopener">
                {t(chave)} <span aria-hidden="true">↗</span>
              </a>
            ))}
          </nav>
          <button className="copy-dialog-cancel" onClick={onClose}>
            {t('aparencia.fechar')}
          </button>
        </div>
      </>
    )
  }

  const permalink = `${window.location.origin}${window.location.pathname}#/livro/${encodeURIComponent(entry.id)}`

  const meta = parsed?.meta ?? {}
  const rows: [string, string][] = []
  const used = new Set<string>()
  for (const key of META_LABELS) {
    const v = formatValue(meta[key])
    used.add(key)
    if (v) rows.push([t(`campo.${key}`), v])
  }
  for (const [key, value] of Object.entries(meta)) {
    if (used.has(key) || key === 'id' || key === 'related') continue
    const v = formatValue(value)
    if (v) rows.push([key, v])
  }
  if (rows.length === 0) rows.push([t('campo.title'), entry.titulo], [t('campo.author'), entry.autor])
  if (parsed) rows.push([t('detalhes.tamanho'), formatBytes(parsed.bytes)])
  if (parsed?.headings.length) rows.push([t('detalhes.secoes'), String(parsed.headings.length)])
  rows.push([t('detalhes.caminho'), entry.arquivo])
  // Fase 6: a citação pronta, a mesma do topo da página no rolo
  const citacao = entry.local ? null : comoCitar(meta, entry.id, idioma)
  if (citacao) rows.push([t('detalhes.comoCitar'), citacao.texto])

  return (
    <>
      <div className="sidebar-backdrop" onClick={onClose} aria-hidden="true" />
      <div className="copy-dialog details-dialog" role="dialog" aria-modal="true" aria-label={t('detalhes.arquivo')} ref={caixaRef}>
        <div className="dialog-topo">
          <h2>{t('detalhes')}</h2>
          <button className="dialog-fechar" onClick={onClose} aria-label={t('aparencia.fechar')}>
            <span aria-hidden="true">Χ</span>
          </button>
        </div>
        <dl className="details-list">
          {rows.map(([label, value]) => (
            <div key={label} className="details-row">
              <dt>{label}</dt>
              <dd>{value}</dd>
            </div>
          ))}
        </dl>
        {!entry.local && (
          <>
            {/* EPUB (2026-12-14): o mesmo .md passado no Pandoc durante o deploy
                (scripts/epub/gerar_epubs.py). O botão abre a página de download,
                não o arquivo: lá ficam a ficha, o pedido de apoio e, se a
                licença deixar, o anúncio. Abre fora do app, como o Pórtico. */}
            {entry.autor !== 'Personagem' && !entry.dicionario && (
              <a className="wikilink-box-open" href={`/baixar/${encodeURIComponent(entry.id)}.html`} target="_blank" rel="noopener">
                {t('detalhes.baixarEpub')} <span aria-hidden="true">↗</span>
              </a>
            )}
            <button className="wikilink-box-open" onClick={() => copiar(permalink, 'app')}>
              {t(copied === 'app' ? 'detalhes.copiado' : 'detalhes.copiarLink')}
            </button>
            {/* Dois links para a mesma obra, porque são dois leitores diferentes.
                O de cima abre no app, com tudo que o app tem. O de baixo é o rolo
                estático: texto escrito no HTML, que uma IA consegue ler ao buscar
                a URL — coisa que a rota #/livro/… não permite, por ser SPA. */}
            <button className="wikilink-box-open" onClick={() => copiar(roloUrl(entry.id), 'rolo')}>
              {t(copied === 'rolo' ? 'detalhes.copiado' : 'detalhes.copiarLinkIA')}
            </button>
            {citacao && (
              <>
                <button className="wikilink-box-open" onClick={() => copiar(citacao.texto, 'citacao')}>
                  {t(copied === 'citacao' ? 'detalhes.copiado' : 'detalhes.copiarCitacao')}
                </button>
                <button className="wikilink-box-open" onClick={() => copiar(citacao.bibtex, 'bibtex')}>
                  {t(copied === 'bibtex' ? 'detalhes.copiado' : 'detalhes.copiarBibtex')}
                </button>
              </>
            )}
          </>
        )}
        <button className="copy-dialog-cancel" onClick={onClose}>
          {t('aparencia.fechar')}
        </button>
      </div>
    </>
  )
}

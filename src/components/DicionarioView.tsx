import { useEffect, useMemo, useRef, useState } from 'react'
import type { CatalogEntry } from '../types'
import {
  buscar,
  carregarCatalogoDicionarios,
  chaveDaBusca,
  linkWiktionary,
  ondeHa,
  rotulos,
  verbetes,
  type Dicionario,
  type ResultadoBusca,
  type Verbete,
} from '../lib/dicionarios'
import { parseBook } from '../lib/markdown'
import { FontControls, useFontSize } from './FontControls'
import { useT } from './idiomaContext'

interface Props {
  entry: CatalogEntry
  /** Lema pedido pelo link (#/dicionario/<id>/<lema>). */
  lemaInicial?: string
  onBack: () => void
  onOpenLibrary: () => void
  /** Troca de dicionário mantendo a palavra ("também em"). */
  onTrocar: (id: string, lema: string) => void
}

/**
 * Um dicionário aberto: campo de busca, lista de lemas e o verbete.
 *
 * Não é o Reader de propósito. Uma letra do LSJ tem 5 MB; abrir o arquivo
 * inteiro como livro travaria o celular e não serviria a quem só quer UMA
 * palavra. Aqui se carrega a letra, se acha o verbete e só ele passa pelo
 * motor do ecossistema (que marca o grego com lang, como no texto).
 */
export function DicionarioView({ entry, lemaInicial, onBack, onOpenLibrary, onTrocar }: Props) {
  const t = useT()
  const { decrease, increase } = useFontSize()
  const [todos, setTodos] = useState<Dicionario[]>([])
  const [erro, setErro] = useState<string | null>(null)
  const [busca, setBusca] = useState(lemaInicial ?? '')
  const [resultado, setResultado] = useState<ResultadoBusca | null>(null)
  const [aberto, setAberto] = useState<string | null>(null)
  const [achados, setAchados] = useState<Verbete[] | null>(null)
  const [tambem, setTambem] = useState<Dicionario[]>([])
  const [nomes, setNomes] = useState<Record<string, string>>({})
  const campoRef = useRef<HTMLInputElement>(null)

  const dic = todos.find((d) => `dicionario:${d.id}` === entry.id) ?? null

  useEffect(() => {
    carregarCatalogoDicionarios()
      .then((c) => setTodos(c.dicionarios))
      .catch((e: unknown) => setErro(String(e)))
  }, [])

  // Busca enquanto se digita, com um respiro para não pesquisar a cada letra
  useEffect(() => {
    if (!dic) return
    const texto = busca
    if (!chaveDaBusca(texto, dic.lingua)) {
      setResultado(null)
      return
    }
    let vivo = true
    const id = window.setTimeout(() => {
      buscar(texto, dic, todos)
        .then((r) => {
          if (!vivo) return
          setResultado(r)
          rotulos(dic, todos, [...r.exatos.map((x) => x.chave), ...r.comecam])
            .then((n) => vivo && setNomes(n))
            .catch(() => {})
          // Achou exatamente uma palavra: abre direto, sem pedir mais um toque
          if (r.exatos.length >= 1) setAberto(r.exatos[0].chave)
        })
        .catch((e: unknown) => vivo && setErro(String(e)))
    }, 180)
    return () => {
      vivo = false
      window.clearTimeout(id)
    }
  }, [busca, dic, todos])

  useEffect(() => {
    if (!dic || !aberto) {
      setAchados(null)
      setTambem([])
      return
    }
    let vivo = true
    setAchados(null)
    verbetes(dic, aberto)
      .then((v) => vivo && setAchados(v))
      .catch((e: unknown) => vivo && setErro(String(e)))
    ondeHa(aberto, dic.lingua, todos)
      .then((ds) => vivo && setTambem(ds.filter((d) => d.id !== dic.id)))
      .catch(() => {})
    window.history.replaceState(null, '', `#/dicionario/${encodeURIComponent(dic.id)}/${encodeURIComponent(aberto)}`)
    return () => {
      vivo = false
    }
  }, [aberto, dic, todos])

  const corpos = useMemo(
    () => (achados ?? []).map((v) => ({ lema: v.lema, corpo: parseBook(v.corpo).body })),
    [achados],
  )

  const lang = dic?.lingua ?? undefined
  const ehWiktionary = dic?.id.startsWith('wiktionary') ?? false

  return (
    <div className="reader dicionario">
      <header className="reader-header">
        <button className="library-button phi-button" onClick={onOpenLibrary} aria-label={t('biblioteca.abrir')}>
          Φ
        </button>
        <span className="marca-separador" aria-hidden="true" />
        <button className="back-button" onClick={onBack} aria-label={t('catalogo.voltar')}>
          ←
        </button>
        <span className="reader-title">
          <span className="marca-nome">Pedra Angular</span>
          <span className="reader-title-texto">{entry.titulo}</span>
        </span>
        <FontControls decrease={decrease} increase={increase} />
      </header>
      <div className="cornija-linha" aria-hidden="true" />
      <div className="cornija-vao" aria-hidden="true" />
      <div className="cornija-linha" aria-hidden="true" />

      <main id="texto-da-leitura" tabIndex={-1} className="reader-body dicionario-corpo" aria-label={entry.titulo}>
        {erro && <p className="reader-error">{t('leitura.erro', { erro })}</p>}
        {!dic && !erro && <p className="reader-loading">{t('leitura.carregando')}</p>}
        {dic && (
          <>
            <p className="dicionario-subtitulo">{dic.subtitulo}</p>
            <div className="dicionario-busca">
              <input
                ref={campoRef}
                type="search"
                lang={lang}
                value={busca}
                autoFocus={!lemaInicial}
                autoCapitalize="off"
                autoCorrect="off"
                spellCheck={false}
                onChange={(e) => {
                  setBusca(e.target.value)
                  setAberto(null)
                }}
                onKeyDown={(e) => {
                  if (e.key === 'Escape' && busca) {
                    e.preventDefault()
                    e.stopPropagation()
                    setBusca('')
                    setAberto(null)
                  }
                }}
                placeholder={t(dic.lingua === 'grc' ? 'dicionario.buscarGrego' : 'dicionario.buscarLatim')}
                aria-label={t('dicionario.buscar')}
              />
              {busca && (
                <button
                  className="lib-search-limpar"
                  onClick={() => {
                    setBusca('')
                    setAberto(null)
                    campoRef.current?.focus()
                  }}
                  aria-label={t('biblioteca.limparPesquisa')}
                >
                  ✕
                </button>
              )}
            </div>
            <p className="dicionario-dica">
              {t('dicionario.dica', { n: dic.verbetes.toLocaleString() })}
            </p>

            {resultado && (resultado.exatos.length > 1 || resultado.comecam.length > 0) && (
              <nav className="dicionario-lemas" aria-label={t('dicionario.lemas')}>
                {resultado.exatos.map((x) => (
                  <button
                    key={`e:${x.chave}`}
                    lang={lang}
                    className={`dicionario-lema${aberto === x.chave ? ' dicionario-lema-ativo' : ''}`}
                    aria-current={aberto === x.chave ? 'true' : undefined}
                    onClick={() => setAberto(x.chave)}
                  >
                    {nomes[x.chave] ?? x.chave}
                    {x.porForma && <span className="dicionario-por-forma"> · {t('dicionario.formaDe')}</span>}
                  </button>
                ))}
                {/* Com a palavra achada, a lista de parecidas encolhe: o verbete é o
                    que se veio buscar, e 60 botões o empurrariam para fora da tela. */}
                {resultado.comecam.slice(0, resultado.exatos.length ? 8 : undefined).map((c) => (
                  <button
                    key={`c:${c}`}
                    lang={lang}
                    className={`dicionario-lema${aberto === c ? ' dicionario-lema-ativo' : ''}`}
                    aria-current={aberto === c ? 'true' : undefined}
                    onClick={() => setAberto(c)}
                  >
                    {nomes[c] ?? c}
                  </button>
                ))}
              </nav>
            )}
            {resultado && !resultado.exatos.length && !resultado.comecam.length && (
              <p className="dicionario-nada">{t('dicionario.nada', { palavra: busca.trim() })}</p>
            )}

            {aberto && achados === null && <p className="reader-loading">{t('leitura.carregando')}</p>}
            {aberto && achados && !achados.length && (
              <p className="dicionario-nada">{t('dicionario.naoNeste', { dicionario: dic.titulo })}</p>
            )}
            {corpos.map((v, i) => (
              <article key={i} className="dicionario-verbete">
                <h2 lang={lang}>{v.lema}</h2>
                {v.corpo}
                {ehWiktionary && (
                  <p className="dicionario-fonte-verbete">
                    <a href={linkWiktionary(v.lema, dic.lingua)} target="_blank" rel="noopener noreferrer">
                      {t('dicionario.noWiktionary')}
                    </a>
                  </p>
                )}
              </article>
            ))}
            {aberto && tambem.length > 0 && (
              <p className="dicionario-tambem">
                {t('dicionario.tambemEm')}{' '}
                {tambem.map((d, i) => (
                  <span key={d.id}>
                    {i > 0 && ' · '}
                    <button className="dicionario-link" onClick={() => onTrocar(d.id, aberto)}>
                      {d.titulo}
                    </button>
                  </span>
                ))}
              </p>
            )}

            {/* Crédito à vista, sempre: as licenças (CC BY-SA, Perseus,
                Wiktionary) pedem atribuição, e quem lê precisa saber de onde
                vem o verbete. */}
            <footer className="dicionario-credito">
              <p>
                <strong>{dic.titulo}</strong> · {dic.autor} · {t('dicionario.licenca')}: {dic.licenca}
              </p>
              <p>{dic.credito}</p>
              <p>
                <a href={dic.origem} target="_blank" rel="noopener noreferrer">
                  {dic.origem.replace(/^https?:\/\//, '')}
                </a>
              </p>
            </footer>
          </>
        )}
      </main>
    </div>
  )
}

import { useEffect, useMemo, useRef, useState } from 'react'
import type { CatalogEntry } from '../types'
import {
  buscar,
  carregarCatalogoDicionarios,
  chaveDaBusca,
  carregarIndice,
  entradasDaLetra,
  grupoDa,
  sumarioDoDicionario,
  type Entrada,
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
import { Sidebar } from './Sidebar'
import type { HeadingInfo } from '../lib/markdown'
import { useT } from './idiomaContext'

interface Props {
  entry: CatalogEntry
  /** Lema pedido pelo link (#/dicionario/<id>/<lema>). */
  lemaInicial?: string
  onBack: () => void
  onOpenLibrary: () => void
  /** Troca de dicionário mantendo a palavra ("também em"). */
  onTrocar: (id: string, lema: string) => void
  onOpenAppearance: () => void
  sumarioFixo?: boolean
  onAlternarSumarioFixo?: () => void
}

type Sumario = Awaited<ReturnType<typeof sumarioDoDicionario>>

/** Arquivo de lemas sem letra própria (LSJ "_", fragmentos entre colchetes). */
const ehLetra = (l: string) => /^\p{L}$/u.test(l)

/**
 * Um dicionário aberto: campo de busca, lista de lemas e o verbete.
 *
 * Não é o Reader de propósito. Uma letra do LSJ tem 5 MB; abrir o arquivo
 * inteiro como livro travaria o celular e não serviria a quem só quer UMA
 * palavra. Aqui se carrega a letra, se acha o verbete e só ele passa pelo
 * motor do ecossistema (que marca o grego com lang, como no texto).
 */
export function DicionarioView({
  entry,
  lemaInicial,
  onBack,
  onOpenLibrary,
  onTrocar,
  onOpenAppearance,
  sumarioFixo,
  onAlternarSumarioFixo,
}: Props) {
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
  // FOLHEAR (2026-12-06, pedido do Διαφορεύς): sem palavra em mente, escolhe-se
  // a letra, depois o grupo (αβ…), e a lista de palavras é para tocar.
  const [letra, setLetra] = useState<string | null>(null)
  const [grupo, setGrupo] = useState<string | null>(null)
  const [sumario, setSumario] = useState<Sumario>([])
  const [daLetra, setDaLetra] = useState<Entrada[] | null>(null)
  const [tocOpen, setTocOpen] = useState(false)
  const topoRef = useRef<HTMLDivElement>(null)

  const dic = todos.find((d) => `dicionario:${d.id}` === entry.id) ?? null

  useEffect(() => {
    carregarCatalogoDicionarios()
      .then((c) => setTodos(c.dicionarios))
      .catch((e: unknown) => setErro(String(e)))
  }, [])

  useEffect(() => {
    if (!dic) return
    sumarioDoDicionario(dic).then(setSumario).catch(() => {})
  }, [dic])

  // A letra aberta, na ordem do dicionário: lista de folhear e anterior/próximo
  useEffect(() => {
    if (!dic || !letra) {
      setDaLetra(null)
      return
    }
    let vivo = true
    setDaLetra(null)
    entradasDaLetra(dic, letra)
      .then((es) => vivo && setDaLetra(es))
      .catch((e: unknown) => vivo && setErro(String(e)))
    return () => {
      vivo = false
    }
  }, [dic, letra])

  // Verbete aberto pela busca: a letra dele passa a ser a de folhear, para o
  // anterior/próximo funcionar dali em diante
  useEffect(() => {
    if (!dic || !aberto) return
    carregarIndice(dic)
      .then((i) => {
        const l = i[aberto]?.[0]
        if (l) {
          setLetra(l)
          setGrupo(grupoDa(aberto))
        }
      })
      .catch(() => {})
  }, [dic, aberto])

  const irPara = (l: string | null, g: string | null, chave: string | null) => {
    setBusca('')
    setResultado(null)
    setLetra(l)
    setGrupo(g)
    setAberto(chave)
    topoRef.current?.scrollIntoView({ block: 'start' })
  }

  const doGrupo = useMemo(
    () => (daLetra && grupo ? daLetra.filter((e) => grupoDa(e.chave) === grupo) : null),
    [daLetra, grupo],
  )
  const posicao = daLetra && aberto ? daLetra.findIndex((e) => e.chave === aberto) : -1
  const anterior = posicao > 0 ? daLetra![posicao - 1] : null
  const proximo = posicao >= 0 && posicao < daLetra!.length - 1 ? daLetra![posicao + 1] : null

  const letras = useMemo(
    () => [...sumario.filter((s) => ehLetra(s.letra)), ...sumario.filter((s) => !ehLetra(s.letra))],
    [sumario],
  )
  const rotuloLetra = (l: string) => (ehLetra(l) ? l.toUpperCase() : t('dicionario.outros'))
  const headings = useMemo<HeadingInfo[]>(
    () =>
      letras.flatMap((s) => [
        { depth: 1, text: `${rotuloLetra(s.letra)} · ${s.n.toLocaleString()}`, id: `letra:${s.letra}` },
        // Só a letra aberta mostra os grupos: com todos, o sumário do LSJ
        // passava de 500 linhas
        ...(s.letra === letra && s.grupos.length > 1
          ? s.grupos.map((g) => ({ depth: 2, text: `${g.grupo}… · ${g.n.toLocaleString()}`, id: `grupo:${s.letra}:${g.grupo}` }))
          : []),
      ]),
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [letras, letra],
  )
  const gruposDaLetra = sumario.find((s) => s.letra === letra)?.grupos ?? []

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
        <button className="toc-button phi-button" onClick={() => setTocOpen(true)} aria-label={t('dicionario.sumario')}>
          Ξ
        </button>
      </header>
      <div className="cornija-linha" aria-hidden="true" />
      <div className="cornija-vao" aria-hidden="true" />
      <div className="cornija-linha" aria-hidden="true" />

      <Sidebar
        headings={headings}
        names={[]}
        open={tocOpen || !!sumarioFixo}
        fixo={sumarioFixo}
        onAlternarFixo={onAlternarSumarioFixo}
        onClose={() => {
          if (sumarioFixo) onAlternarSumarioFixo?.()
          setTocOpen(false)
        }}
        secaoAtual={grupo && letra ? `grupo:${letra}:${grupo}` : letra ? `letra:${letra}` : undefined}
        onNavigate={(id) => {
          if (!sumarioFixo) setTocOpen(false)
          const [tipo, l, g] = id.split(':')
          if (tipo === 'letra') {
            const s = sumario.find((x) => x.letra === l)
            irPara(l, s && s.grupos.length === 1 ? s.grupos[0].grupo : null, null)
          } else irPara(l, g, null)
        }}
        onAppearance={() => {
          setTocOpen(false)
          onOpenAppearance()
        }}
      />

      <main id="texto-da-leitura" tabIndex={-1} className="reader-body dicionario-corpo" aria-label={entry.titulo}>
        {erro && <p className="reader-error">{t('leitura.erro', { erro })}</p>}
        {!dic && !erro && <p className="reader-loading">{t('leitura.carregando')}</p>}
        {dic && (
          <>
            <div ref={topoRef} />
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

            {/* FOLHEAR: as letras sempre à mão; com uma aberta, os grupos; com
                um grupo, as palavras. O mesmo caminho está no sumário (Ξ). */}
            {!busca && (
              <nav className="dicionario-folhear" aria-label={t('dicionario.folhear')}>
                <div className="dicionario-letras">
                  {letras.map((s) => (
                    <button
                      key={s.letra}
                      lang={lang}
                      className={`dicionario-letra${letra === s.letra ? ' dicionario-lema-ativo' : ''}`}
                      aria-current={letra === s.letra ? 'true' : undefined}
                      onClick={() => irPara(s.letra, s.grupos.length === 1 ? s.grupos[0].grupo : null, null)}
                    >
                      {rotuloLetra(s.letra)}
                    </button>
                  ))}
                </div>
                {letra && !aberto && gruposDaLetra.length > 1 && (
                  <div className="dicionario-lemas">
                    {gruposDaLetra.map((g) => (
                      <button
                        key={g.grupo}
                        lang={lang}
                        className={`dicionario-lema${grupo === g.grupo ? ' dicionario-lema-ativo' : ''}`}
                        aria-current={grupo === g.grupo ? 'true' : undefined}
                        onClick={() => irPara(letra, g.grupo, null)}
                      >
                        {g.grupo}… <span className="dicionario-por-forma">{g.n}</span>
                      </button>
                    ))}
                  </div>
                )}
                {letra && !aberto && !grupo && gruposDaLetra.length > 1 && (
                  <p className="dicionario-dica">{t('dicionario.escolhaGrupo')}</p>
                )}
                {!letra && <p className="dicionario-dica">{t('dicionario.escolhaLetra')}</p>}
                {grupo && !aberto && doGrupo === null && <p className="reader-loading">{t('leitura.carregando')}</p>}
                {grupo && !aberto && doGrupo && (
                  <ul className="dicionario-lista" lang={lang}>
                    {doGrupo.map((e, i) => (
                      <li key={e.chave}>
                        {/* palavra e ponto colados (nowrap): a linha nunca começa com «·» */}
                        <span className="dicionario-sem-quebra">
                          <button className="dicionario-link" onClick={() => irPara(letra, grupo, e.chave)}>
                            {e.lema}
                          </button>
                          {i < doGrupo.length - 1 && <span className="dicionario-ponto" aria-hidden="true">{'\u00a0·'}</span>}
                        </span>{' '}
                      </li>
                    ))}
                  </ul>
                )}
                {aberto && grupo && (
                  <p className="dicionario-voltar-grupo">
                    <button className="dicionario-link" onClick={() => irPara(letra, grupo, null)}>
                      ↑ {t('dicionario.todasDoGrupo', { grupo: `${grupo}…` })}
                    </button>
                  </p>
                )}
              </nav>
            )}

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
            {aberto && (anterior || proximo) && (
              <nav className="dicionario-vizinhos" aria-label={t('dicionario.vizinhos')}>
                {anterior ? (
                  <button className="dicionario-lema" lang={lang} onClick={() => irPara(letra, grupoDa(anterior.chave), anterior.chave)}>
                    ← {anterior.lema}
                  </button>
                ) : <span />}
                {proximo && (
                  <button className="dicionario-lema" lang={lang} onClick={() => irPara(letra, grupoDa(proximo.chave), proximo.chave)}>
                    {proximo.lema} →
                  </button>
                )}
              </nav>
            )}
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

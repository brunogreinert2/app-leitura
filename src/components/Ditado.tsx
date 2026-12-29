import { useEffect, useLayoutEffect, useRef, useState } from 'react'
import { createPortal } from 'react-dom'
import { ditadoSuportado, useDitado, type Ditado } from '../lib/ditado'
import { useT } from './idiomaContext'
import { IconeMicrofone } from './IconeMicrofone'

/** O que o ditado tem a dizer: ouvindo, a frase que se forma, ou o que falhou. */
export function RecadoDoDitado({ ditado }: { ditado: Ditado }) {
  const t = useT()
  const { estado, previa, aviso, primeiraVez, dispensarAviso } = ditado
  const alerta = aviso && (
    <div className="ditado-recado ditado-recado-erro" role="alert">
      <span>{t(aviso)}</span>
      <button onClick={dispensarAviso} aria-label={t('ditado.fecharAviso')}>
        ✕
      </button>
    </div>
  )
  if (estado === 'parado') return alerta
  // No editor o aviso de "não ouvi nada" convive com o microfone ligado.
  return (
    <>
      {alerta}
      <div className="ditado-recado">
        {/* Só o estado é anunciado: a prévia muda a cada palavra, e um leitor de
            tela falando por cima entraria no microfone. */}
        <strong role="status">{t(estado === 'pedindo' ? 'ditado.permita' : 'ditado.ouvindo')}</strong>
        {previa && <span aria-hidden="true"> {previa}</span>}
        {primeiraVez && <p className="ditado-privacidade">{t('ditado.privacidade')}</p>}
      </div>
    </>
  )
}

/** O microfone de um campo de pesquisa: uma fala, e ela vira a pesquisa. */
export function BotaoDitado({
  aoTexto,
  className,
  ativo = true,
}: {
  aoTexto: (texto: string) => void
  className?: string
  /** Painel que se fecha sem sair do DOM (a biblioteca): fechado, solta o microfone. */
  ativo?: boolean
}) {
  const t = useT()
  const ditado = useDitado({ modo: 'busca', aoTexto })
  const { estado, aviso, alternar, soltar, dispensarAviso } = ditado
  const botaoRef = useRef<HTMLButtonElement>(null)
  const [topo, setTopo] = useState(0)
  const ligado = estado !== 'parado'
  const comRecado = ligado || aviso !== null

  useEffect(() => {
    if (ativo) return
    soltar()
    dispensarAviso()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [ativo])

  // Logo abaixo do botão, e não no pé da tela: lá o teclado do celular tapa.
  useLayoutEffect(() => {
    if (comRecado && botaoRef.current) setTopo(botaoRef.current.getBoundingClientRect().bottom + 8)
  }, [comRecado])

  if (!ditadoSuportado) return null
  return (
    <>
      <button
        ref={botaoRef}
        type="button"
        className={`ditado-botao${ligado ? ' ditado-ligado' : ''}${className ? ` ${className}` : ''}`}
        onPointerDown={(e) => e.preventDefault()}
        onClick={alternar}
        aria-label={t(ligado ? 'ditado.parar' : 'ditado.pesquisar')}
        title={t(ligado ? 'ditado.parar' : 'ditado.pesquisar')}
      >
        <IconeMicrofone parar={ligado} />
      </button>
      {comRecado &&
        createPortal(
          <div className="ditado-balao" style={{ top: topo }}>
            <RecadoDoDitado ditado={ditado} />
          </div>,
          botaoRef.current?.closest('[role="dialog"]') ?? document.body,
        )}
    </>
  )
}

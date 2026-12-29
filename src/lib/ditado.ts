import { useCallback, useEffect, useRef, useState } from 'react'
import { useIdiomaAtual } from '../components/idiomaContext'
import type { Chave, Idioma } from './i18n'

/**
 * Ditado: a fala vira texto, pelo reconhecimento de voz do NAVEGADOR
 * (Web Speech API). Sem biblioteca e sem servidor nosso.
 *
 * Quem transcreve é o fabricante: o Chrome manda o áudio ao Google, o Edge à
 * Microsoft, o Safari usa o serviço da Apple; o Firefox de computador faz no
 * próprio aparelho. Por isso, ao contrário do resto do app, isto pede internet
 * na maioria dos navegadores — e o primeiro uso diz a quem a fala vai.
 *
 * Onde a API não existe (Firefox no Android, por exemplo) o botão não aparece:
 * o teclado do celular já tem o microfone dele.
 */

interface Alternativa {
  transcript: string
}
interface Resultado {
  isFinal: boolean
  [i: number]: Alternativa
}
interface Reconhecedor {
  lang: string
  continuous: boolean
  interimResults: boolean
  onstart: (() => void) | null
  onresult: ((e: { results: ArrayLike<Resultado> }) => void) | null
  onerror: ((e: { error: string }) => void) | null
  onend: (() => void) | null
  start(): void
  stop(): void
  abort(): void
}

function construtor(): (new () => Reconhecedor) | null {
  if (typeof window === 'undefined') return null
  const w = window as unknown as Record<string, unknown>
  return (w.SpeechRecognition ?? w.webkitSpeechRecognition ?? null) as
    | (new () => Reconhecedor)
    | null
}

export const ditadoSuportado = construtor() !== null

/** Quem está lendo em voz alta se cala: senão o microfone transcreve a leitura. */
export const EVENTO_DITADO = 'pa:ditado-comecou'

const CHAVE_AVISO = 'ditado-aviso-visto'
/**
 * Silêncio longo. Na pesquisa, fecha o microfone. No editor NÃO: quem pensa em
 * voz alta para e pensa, e o ditado só acaba no Parar (pedido do Διαφορεύς,
 * 2026-12-28). Lá, este tempo só troca a sessão por uma nova, porque o
 * navegador pode ter deixado a antiga muda sem avisar.
 */
const SILENCIO_MAX = 30_000
/**
 * No iOS 27 há sessões que começam e nunca mais avisam nada: nem resultado,
 * nem erro, nem fim (bugs.webkit.org 321436). Sem este limite o botão ficaria
 * "ouvindo" para sempre.
 */
const SEM_SINAL_MAX = 15_000
/** O fim pedido por stop() também pode nunca chegar. */
const ESPERA_DO_FIM = 2_000

const ehAndroid = () => /Android/.test(navigator.userAgent)
const ehApple = () =>
  /iPad|iPhone|iPod/.test(navigator.userAgent) ||
  (/Macintosh/.test(navigator.userAgent) && navigator.maxTouchPoints > 1)

/** pt-PT continua pt-PT; quem usa a interface em português sem dizer qual, pt-BR. */
function linguaDaFala(idioma: Idioma): string {
  const doAparelho = navigator.languages?.find((l) => l.toLowerCase().startsWith(`${idioma}-`))
  return doAparelho ?? (idioma === 'pt' ? 'pt-BR' : 'en-US')
}

/**
 * Junta os pedaços de uma sessão. Alguns Android devolvem a frase crescendo em
 * resultados separados ("o ser", "o ser humano"); somados, ela sairia repetida.
 * Pedaço que recomeça pelo que já se tem SUBSTITUI, em vez de somar.
 */
export function juntarPedacos(pedacos: string[]): string {
  let tudo = ''
  for (const p of pedacos) {
    const novo = p.trim()
    if (!novo) continue
    tudo = novo.toLowerCase().startsWith(tudo.toLowerCase()) ? novo : `${tudo} ${novo}`
  }
  return tudo
}

/**
 * O trecho ditado pronto para entrar entre `antes` e `depois`: com os espaços
 * que faltam e maiúscula em começo de frase.
 */
export function encaixar(antes: string, ditado: string, depois: string): string {
  let texto = ditado.trim()
  if (!texto) return ''
  if (/(^|\n|[.!?…]["'”’)]*\s*)$/.test(antes.slice(-20))) {
    texto = texto[0].toLocaleUpperCase() + texto.slice(1)
  }
  if (antes && !/[\s([{“‘"'*_#>-]$/.test(antes) && !/^[,.;:!?…)]/.test(texto)) texto = ` ${texto}`
  if (/^[\p{L}\p{N}]/u.test(depois)) texto += ' '
  return texto
}

/** Um microfone só: ligar um ditado conclui o que estiver aberto noutro campo. */
let concluirAtual: (() => void) | null = null

export type EstadoDoDitado = 'parado' | 'pedindo' | 'ouvindo'

interface Opcoes {
  /**
   * `texto`: segue ouvindo entre as pausas; `aoTexto` recebe cada trecho pronto,
   * uma vez. `busca`: uma fala só; `aoTexto` recebe a fala inteira a cada
   * palavra nova, para o campo ir mostrando.
   */
  modo: 'texto' | 'busca'
  aoTexto: (texto: string) => void
}

export function useDitado({ modo, aoTexto }: Opcoes) {
  const { idioma } = useIdiomaAtual()
  const [estado, setEstado] = useState<EstadoDoDitado>('parado')
  /** O que já se ouviu e ainda pode mudar (só no modo texto). */
  const [previa, setPrevia] = useState('')
  const [aviso, setAviso] = useState<Chave | null>(null)
  const [primeiraVez, setPrimeiraVez] = useState(false)

  const aoTextoRef = useRef(aoTexto)
  aoTextoRef.current = aoTexto
  const recRef = useRef<Reconhecedor | null>(null)
  const previaRef = useRef('')
  const parandoRef = useRef(false)
  const ultimoSomRef = useRef(0)
  /** Já veio alguma palavra desde que se ligou o microfone? */
  const ouviuRef = useRef(false)
  const relogio = useRef<number | undefined>(undefined)

  const mostrarPrevia = (s: string) => {
    previaRef.current = s
    setPrevia(s)
  }

  const armar = (ms: number, acao: () => void) => {
    window.clearTimeout(relogio.current)
    relogio.current = window.setTimeout(acao, ms)
  }

  /** Solta o microfone sem esperar evento nenhum. O que estava na prévia sai. */
  const soltar = useCallback(() => {
    window.clearTimeout(relogio.current)
    const rec = recRef.current
    recRef.current = null
    if (rec) {
      rec.onstart = rec.onresult = rec.onerror = rec.onend = null
      try {
        rec.abort()
      } catch {
        /* já tinha acabado */
      }
    }
    if (concluirAtual === concluirRef.current) concluirAtual = null
    previaRef.current = ''
    setPrevia('')
    setEstado('parado')
  }, [])

  const entregarPrevia = () => {
    const resto = previaRef.current
    if (!resto) return
    mostrarPrevia('')
    if (modo === 'texto') aoTextoRef.current(resto)
  }

  /** Fecha JÁ e entrega o que estava na prévia: nada do que foi dito se perde. */
  const concluir = () => {
    if (!recRef.current) return
    entregarPrevia()
    soltar()
  }
  const concluirRef = useRef(concluir)
  // Estável de propósito: `concluirAtual` guarda ESTA função e a compara.
  const concluirVivo = useRef(concluir)
  concluirVivo.current = concluir
  useEffect(() => {
    concluirRef.current = () => concluirVivo.current()
  }, [])

  const abrirSessao = () => {
    const Ctor = construtor()
    if (!Ctor) return
    const rec = new Ctor()
    recRef.current = rec
    rec.lang = linguaDaFala(idioma)
    rec.interimResults = true
    /* No Android `continuous` é ignorado ou repete palavras: lá cada fala é uma
       sessão, reaberta em seguida (ver onend). */
    rec.continuous = modo === 'texto' && !ehAndroid()
    let gravados = 0
    const abertaEm = Date.now()
    let ouviuNesta = false

    rec.onstart = () => {
      setEstado('ouvindo')
      if (parandoRef.current) return
      const falta = SILENCIO_MAX - (Date.now() - ultimoSomRef.current)
      armar(ehApple() && !ouviuRef.current ? SEM_SINAL_MAX : Math.max(1000, falta), semSinal)
    }
    rec.onresult = (e) => {
      ultimoSomRef.current = Date.now()
      ouviuRef.current = true
      ouviuNesta = true
      setAviso(null)
      if (!parandoRef.current) armar(SILENCIO_MAX, semSinal)
      const lista = Array.from(e.results)
      if (rec.continuous) {
        while (gravados < lista.length && lista[gravados].isFinal) {
          const pronto = lista[gravados++][0].transcript.trim()
          if (pronto) aoTextoRef.current(pronto)
        }
      }
      const resto = juntarPedacos(lista.slice(gravados).map((r) => r[0].transcript))
      mostrarPrevia(resto)
      // A pontuação final que o Edge e a Apple acrescentam estraga a pesquisa.
      if (modo === 'busca' && resto) aoTextoRef.current(resto.replace(/[.,;:!?…]+$/, ''))
    }
    rec.onerror = ({ error }) => {
      // Silêncio não é defeito, e "aborted" é o próprio navegador encerrando.
      if (error === 'no-speech' || error === 'aborted') return
      parandoRef.current = true
      armar(ESPERA_DO_FIM, () => concluirVivo.current())
      setAviso(
        error === 'audio-capture'
          ? 'ditado.semMicrofone'
          : error === 'network'
            ? 'ditado.semRede'
            : error === 'language-not-supported'
              ? 'ditado.semIdioma'
              : ehApple()
                ? 'ditado.useTeclado'
                : error === 'not-allowed'
                  ? 'ditado.bloqueado'
                  : 'ditado.semServico',
      )
    }
    rec.onend = () => {
      entregarPrevia()
      if (parandoRef.current) return soltar()
      if (modo === 'busca') {
        if (!ouviuRef.current) setAviso('ditado.nadaOuvido')
        return soltar()
      }
      // Uma pausa encerrou a sessão, não o ditado: reabre. Sessão que morre ao
      // nascer espera mais, para não martelar o serviço de voz.
      armar(!ouviuNesta && Date.now() - abertaEm < 1000 ? 2000 : 200, abrirSessao)
    }
    try {
      rec.start()
    } catch {
      setAviso(ehApple() ? 'ditado.useTeclado' : 'ditado.semServico')
      soltar()
    }
  }

  const semSinal = () => {
    if (!ouviuRef.current) setAviso(ehApple() ? 'ditado.useTeclado' : 'ditado.nadaOuvido')
    if (modo === 'busca') return concluirVivo.current()
    // Troca a sessão: guarda o que havia e abre outra, com o botão ainda ligado.
    entregarPrevia()
    const velha = recRef.current
    if (velha) {
      velha.onstart = velha.onresult = velha.onerror = velha.onend = null
      try {
        velha.abort()
      } catch {
        /* já tinha acabado */
      }
    }
    ultimoSomRef.current = Date.now()
    armar(300, abrirSessao)
  }

  const comecar = () => {
    concluirAtual?.()
    concluirAtual = concluirRef.current
    window.dispatchEvent(new Event(EVENTO_DITADO))
    setAviso(null)
    try {
      setPrimeiraVez(localStorage.getItem(CHAVE_AVISO) === null)
      localStorage.setItem(CHAVE_AVISO, '1')
    } catch {
      setPrimeiraVez(true)
    }
    parandoRef.current = false
    ultimoSomRef.current = Date.now()
    ouviuRef.current = false
    setEstado('pedindo')
    abrirSessao()
  }

  /** Para de ouvir, mas espera a última frase ficar pronta. */
  const parar = () => {
    parandoRef.current = true
    armar(ESPERA_DO_FIM, () => concluirVivo.current())
    try {
      recRef.current?.stop()
    } catch {
      concluirVivo.current()
    }
  }

  const alternar = () => {
    if (estado === 'parado') comecar()
    else if (parandoRef.current) concluir()
    else parar()
  }

  // Saiu da tela ou trocou de aba: microfone não fica aberto pelas costas.
  useEffect(() => {
    const escondeu = () => {
      if (document.hidden) concluirVivo.current()
    }
    document.addEventListener('visibilitychange', escondeu)
    return () => {
      document.removeEventListener('visibilitychange', escondeu)
      soltar()
    }
  }, [soltar])

  return {
    estado,
    previa,
    aviso,
    primeiraVez,
    alternar,
    concluir,
    soltar,
    dispensarAviso: () => setAviso(null),
  }
}

export type Ditado = ReturnType<typeof useDitado>

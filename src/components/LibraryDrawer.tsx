import { useRef, useState } from 'react'
import { useDialogoAcessivel } from '../lib/useDialogoAcessivel'
import type { Catalog as CatalogData, CatalogEntry } from '../types'
import { LibraryTree } from './LibraryTree'
import { IconeAlfinete } from './IconeAlfinete'
import { GregaMeandro } from './GregaMeandro'
import { IconeAtualizar } from './IconeAtualizar'
import { IconeLixeira } from './IconeLixeira'
import { useT } from './idiomaContext'
import { BotaoDitado } from './Ditado'

interface Props {
  catalog: CatalogData | null
  open: boolean
  onClose: () => void
  onSelect: (entry: CatalogEntry) => void
  /** Importa .md/.txt do aparelho para o IndexedDB. */
  onAddFiles: (files: File[]) => void
  onRemoveLocal: (entry: CatalogEntry) => void
  /** Abre o editor para digitar/colar um texto novo. */
  onNewText: () => void
  /** Baixa tema, fontes, memória de leitura e textos próprios num .json. */
  onExportData: () => void
  /** Restaura um .json exportado anteriormente (deste ou de outro aparelho). */
  onImportData: (file: File) => void
  /** Força checar se há versão nova do app agora, sem esperar a checagem automática. */
  onCheckUpdate: () => void
  /** Quantos textos há em Meus arquivos; com zero, o "Excluir tudo" nem aparece. */
  totalLocais?: number
  /** Abre o diálogo de dois passos que apaga todos os textos de Meus arquivos. */
  onExcluirTudo?: () => void
  /** Fixar na bancada: só oferecido onde há espaço (ver useTelaLarga). */
  fixo?: boolean
  onAlternarFixo?: () => void
  /** Id do livro aberto agora: a lista o marca com a barra à esquerda. */
  ativo?: string
}

export function LibraryDrawer({
  catalog,
  open,
  onClose,
  onSelect,
  onAddFiles,
  onRemoveLocal,
  onNewText,
  onExportData,
  onImportData,
  onCheckUpdate,
  totalLocais = 0,
  onExcluirTudo,
  fixo,
  onAlternarFixo,
  ativo,
}: Props) {
  /* Painel SOBREPOSTO se comporta como dialogo: o foco entra ao abrir, Esc
     fecha e o foco volta ao botao. Painel FIXADO nao: ali ele faz parte do
     layout, e prender o foco dentro impediria de sair para o texto. */
  const caixaRef = useRef<HTMLElement>(null)
  useDialogoAcessivel(open && !fixo, onClose, caixaRef)
  const t = useT()
  const [query, setQuery] = useState('')
  const campoRef = useRef<HTMLInputElement>(null)
  const fileInputRef = useRef<HTMLInputElement>(null)
  const backupInputRef = useRef<HTMLInputElement>(null)

  return (
    <>
      {/* Fixo não tem véu — mas quem o esconde é o CSS, dentro da media query
          de tela larga. Se a janela encolher e o painel deixar de caber ao
          lado, o véu reaparece sozinho e ele volta a ser uma sobreposição
          comum, com toque fora para fechar. Decidir isso aqui em JS deixaria
          o estado do React podendo discordar do CSS — e a discordância seria
          um painel cobrindo o texto sem como fechá-lo. */}
      {open && (
        <div
          className={`sidebar-backdrop${fixo ? ' veu-de-painel-fixo' : ''}`}
          onClick={onClose}
          aria-hidden="true"
        />
      )}
      {/* `inert` quando fechado: o painel continua no DOM (a animacao de
          deslizar depende disso), mas sai do caminho do Tab e do leitor de
          tela. Sem isto, medido, 33 botoes de paineis FECHADOS ficavam
          tabulaveis — quem navega por teclado atravessava dezenas de controles
          invisiveis antes de chegar ao texto. `aria-hidden` sozinho nao tira do
          Tab; `inert` tira as duas coisas de uma vez. */}
      {/* FILETE DUPLO como elemento proprio, e nao pseudo do painel: o
          painel tem `overflow: auto`, e um pseudo-elemento posicionado
          fora da area de rolagem e RECORTADO — foi por isso que, fixado,
          o painel ficou sem separacao nenhuma. Fixo na tela, ele nao
          depende de quem rola. */}
      {fixo && <div className="filete-duplo filete-duplo-dir" aria-hidden="true" />}
      <nav
        className={`library-drawer${open ? ' library-drawer-open' : ''}${fixo ? ' painel-fixo' : ''}`}
        aria-label={t('biblioteca')}
        aria-hidden={!open}
        inert={!open}
        ref={caixaRef}
      >
        {/* A grega abre o painel: é o mesmo meandro do alfinete e da capa do
            glossário impresso. Marca o começo da zona sem precisar de uma
            borda em volta dela. */}
        <GregaMeandro className="painel-grega" />
        <div className="sidebar-header">
          <h2>{t('biblioteca')}</h2>
          {onAlternarFixo && (
            <button
              className="painel-alfinete"
              onClick={onAlternarFixo}
              aria-pressed={!!fixo}
              aria-label={t(fixo ? 'painel.soltarBiblioteca' : 'painel.fixarBiblioteca')}
              title={t(fixo ? 'painel.soltarBiblioteca' : 'painel.fixar')}
            >
              <IconeAlfinete />
            </button>
          )}
          <button className="sidebar-close" onClick={onClose} aria-label={t('biblioteca.fechar')}>
            ✕
          </button>
        </div>
        {/* O ✕ DE LIMPAR É DO APP, não do navegador. O do navegador só existe
            no computador: o Safari do iPhone não desenha nenhum, e lá não havia
            como apagar a pesquisa senão apagando letra por letra. Um botão só,
            igual em todo aparelho — o do navegador é escondido no CSS para não
            aparecerem dois. Esc no campo também limpa, como o do navegador
            fazia (e só um segundo Esc fecha o painel). */}
        <div className="lib-search">
          <input
            ref={campoRef}
            type="search"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === 'Escape' && query) {
                e.preventDefault()
                e.stopPropagation()
                setQuery('')
              }
            }}
            placeholder={t('biblioteca.pesquisarDica')}
            aria-label={t('biblioteca.pesquisar')}
          />
          {query && (
            <button
              className="lib-search-limpar"
              onClick={() => {
                setQuery('')
                campoRef.current?.focus()
              }}
              aria-label={t('biblioteca.limparPesquisa')}
            >
              ✕
            </button>
          )}
          <BotaoDitado aoTexto={setQuery} ativo={open} />
        </div>
        <div className="lib-import">
          <button
            className="toc-action"
            onClick={() => fileInputRef.current?.click()}
            aria-label={t('biblioteca.adicionar')}
          >
            {t('acao.adicionar')}
          </button>
          <button className="toc-action" onClick={onNewText} aria-label={t('biblioteca.novoTexto')}>
            {t('acao.novo')}
          </button>
          <input
            ref={fileInputRef}
            type="file"
            accept=".md,.txt,text/markdown,text/plain"
            multiple
            hidden
            onChange={(e) => {
              // FileList é "viva": copia ANTES de limpar o campo,
              // senão a leitura assíncrona encontra a lista vazia
              const files = Array.from(e.target.files ?? [])
              e.target.value = ''
              if (files.length) onAddFiles(files)
            }}
          />
        </div>
        <div className="lib-import">
          <button className="toc-action" onClick={onExportData} aria-label={t('biblioteca.exportar')}>
            {t('acao.exportar')}
          </button>
          <button
            className="toc-action"
            onClick={() => backupInputRef.current?.click()}
            aria-label={t('biblioteca.importar')}
          >
            {t('acao.importar')}
          </button>
          <input
            ref={backupInputRef}
            type="file"
            accept=".json,application/json"
            hidden
            onChange={(e) => {
              const file = e.target.files?.[0]
              e.target.value = ''
              if (file) onImportData(file)
            }}
          />
        </div>
        <div className="lib-import">
          <button
            className="toc-action toc-action-larga"
            onClick={onCheckUpdate}
            aria-label={t('biblioteca.verificarAtualizacao')}
          >
            <IconeAtualizar />
            {t('acao.atualizar')}
            {/* O atalho fica dito, e não escondido: quem descobre o F5 deixa
                de precisar abrir o painel para atualizar. */}
            <span className="toc-action-atalho" aria-hidden="true">F5</span>
          </button>
        </div>
        {!catalog && <p className="lib-empty">{t('biblioteca.carregando')}</p>}
        {catalog && (
          <LibraryTree
            entries={catalog.livros}
            onSelect={onSelect}
            onRemove={onRemoveLocal}
            query={query}
            ativo={ativo}
          />
        )}
        {/* NO FIM DO PAINEL, depois da lista: apagar é o único gesto desta
            área que não se desfaz sozinho, e no topo ficava fácil demais de
            tocar sem querer (sobretudo no celular). Aqui só chega quem rolou
            até ele de propósito. */}
        {totalLocais > 0 && onExcluirTudo && (
          <div className="lib-import lib-fim">
            <button
              className="toc-action toc-action-larga botao-perigo"
              onClick={onExcluirTudo}
              aria-label={t('biblioteca.excluirTudo')}
            >
              <IconeLixeira />
              <span>{t('acao.excluirTudo')}</span>
            </button>
          </div>
        )}
      </nav>
    </>
  )
}

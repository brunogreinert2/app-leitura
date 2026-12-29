# App Leitura — Pedra Angular

PWA de leitura, **somente leitura**, para o corpus em Markdown/YAML dos projetos Pedra Angular e Sapiencial. Leveza cognitiva e técnica; acessibilidade (baixa visão) é prioridade de primeira classe, não polish.

Ferramentas do ecossistema: `C:\Claude\portico\ECOSSISTEMA.md`. Antes de
escrever script novo, ver ali qual ferramenta já faz a tarefa (seção 2.2).

## Stack

- Vite + React + TypeScript
- PWA via `vite-plugin-pwa` (service worker, offline completo)
- Markdown: `unified`/`remark` com plugins customizados (wikilinks, notas de rodapé, marcadores `[n.n]`, YAML front matter via `gray-matter`)
- Armazenamento de livros importados: IndexedDB (via `idb`)
- Livros embarcados: arquivos `.md` estáticos em `public/livros/` + `catalogo.json`
- Deploy alvo: GitHub Pages (atualização do corpus = git push)
- **Sem** framework de UI pesado. CSS próprio ou Tailwind, nada além.

## Regras do domínio (inegociáveis)

1. Existem duas camadas do mesmo corpus:
   - **ACERVO** — fonte canônica, CommonMark puro (notas `[^n]` nos escopos `[^intro1]`, `[^ap1]`, `[^pa1]`; marcadores `[n.n]`; YAML obrigatório; a sintaxe é a do formato comum, NORMAS N7 v3: `>`, `[[wikilink]]`, `![]()` e `{{img:id}}` são permitidos). Intocável, feito para durar e para imprimir. O app NUNCA lê nem toca o acervo diretamente.
   - **CÓPIAS DE LEITURA** — espelho flexível dos mesmos livros (hoje no Obsidian). Podem conter wikilinks `[[ ]]`, inclusive criados pelo usuário. **É esta camada que o app consome.**
2. O app nunca edita, nunca grava de volta, nunca altera o arquivo de origem — nem cópia, nem acervo.
3. Wikilinks são recurso opcional por arquivo: presença habilita preview/índice de nomes, ausência não quebra nada.
4. Marcadores canônicos (`[1.1]`, Bekker `1094a1`, Stephanus `514a`, versículo `Jo 1:1`, SVF, PG/PL) nunca são reformatados. São endereços, não texto.
5. O campo YAML `sistema_referencia` (bekker | stephanus | versiculo | capitulo-secao | svf | ...) informa a busca canônica. Se ausente, só busca livre.
6. Copiar devolve texto limpo — sem artefatos de renderização, sem marcação interna do app.
7. `.txt` é fallback degradado (sem YAML, sem estrutura): mostrar o que der, não forçar.

## Comportamentos-chave da UI

- Wikilink: tap → preview inline flutuante (fecha no X); long press → navegação real.
- Nota de rodapé: tap → caixa inline; long press → lista completa de notas. Botão "voltar ao texto" com alvo de toque GRANDE.
- Sidebar/sumário: recolhe/expande por capítulo; inclui um "capítulo" auto-gerado: índice de nomes a partir dos wikilinks do texto.
- Colapso de seção no corpo do texto; copiar respeita (ou não, escolha do usuário) o estado de colapso — inclusive "recolher tudo e copiar o livro inteiro".
- Pinch-to-zoom nativo desde o primeiro protótipo, sem limite superior tímido (uma letra na tela inteira é caso de uso válido — baixa visão).
- Alto contraste e tamanho de fonte ajustável.
- Busca: livre (Ctrl+F) + por referência canônica quando `sistema_referencia` presente.

## Performance

Textos longos (capítulos bíblicos inteiros, verbetes extensos) precisam rolar liso em celular fraco. Virtualizar a renderização se necessário. Medir antes de adicionar qualquer dependência.

## Mexeu no leitor? Rode a tortura

`C:\Claude\parser\` é o motor de leitura do ecossistema (`proposta.md`).
**`src/motor/` é cópia, não se edita aqui**: a fonte é `C:\Claude\parser\motor\`;
edite lá, rode `npm run espalhar` em `C:\Claude\parser` e commite a cópia nova
aqui. Uma cópia editada à mão é barrada no pre-commit e no deploy
(`scripts/conferir-motor.mjs`). Antes de commitar mudança no motor ou em
`src/lib/markdown.tsx` / `printSection.ts`: `npm run tortura` dentro de
`C:\Claude\parser`. São 34
casos (`tortura/casos/*.md`) passados pelo `parseBook` de verdade; a regra é
"desenha ou mostra como texto, nada some". Sai com erro se algum caso piorar.
Os ◐ são pendentes conhecidos, cada um com o motivo no próprio caso.

## Convenções de código

- Português nos textos de UI; código e identificadores em inglês.
- Commits pequenos e frequentes, mensagens em português.
- Antes de concluir qualquer fase: rodar build, testar offline, testar num viewport mobile.

## Operação (como mexer no site publicado)

- **Site**: https://pedraangular.app.br (GitHub Pages, repo
  `brunogreinert2/app-leitura`, domínio via registro.br). Deploy é
  automático: `git push` na master → GitHub Actions builda e publica
  em ~1 min. Se o passo "deploy" falhar com "try again later", é
  soluço do Pages: `gh run rerun <id> --failed`.
- **Adicionar livros**: o jeito certo é o Guardião (`/guardiao`,
  `.claude/skills/guardiao/SKILL.md`), que faz tudo abaixo. À mão: conferir o arquivo em
  https://pedraangular.app.br/portico/contribuir.html, copiar para
  `public/livros/<PASTA>/` (pasta = menu da biblioteca) e commitar. Desde
  2026-09-30 o portão roda sozinho o `gera:catalogo` (e o `gera:personagens`,
  para PERSONAGENS/) quando o commit traz texto fora do catálogo; o gerador só
  acrescenta, não toca entradas já ajustadas. Build local não é preciso: o
  deploy faz. Personagens: `.md` em `public/livros/PERSONAGENS/` +
  `npm run gera:personagens`. Guia completo: `docs/COMO_EDITAR.md`.
- **Cores/temas**: variáveis CSS por `[data-theme]` no topo de
  `src/styles.css`; lista de temas (com preview) em
  `src/components/ThemeDialog.tsx`. Contraste mínimo 7:1 (WCAG
  reforçado) — nunca "cinza escuro sobre preto".
- **Links permanentes**: `#/livro/<id>` e `#/livro/<id>/<ref>` (ref
  canônica, ex. `Sl 23:1`, `5.4`). O `id` do catálogo é eterno: nunca
  renomear ids publicados.
- **Ícones gregos da toolbar**: Φ abre a biblioteca (marca do app),
  Ξ abre o sumário — manter a identidade grega.
- **Testar local**: `npm run dev` (localhost:5173). Antes de publicar:
  `npm run build` precisa passar limpo.
- **Rolos estáticos** (`/rolo/<id>.html`): cópia de cada obra com o texto
  escrito no `<body>`, para quem lê a URL sem executar JS — crawler, e a
  maioria dos agentes de IA. A SPA entrega casca vazia para esses; o rolo
  entrega a obra. Gerado por `scripts/rolo/gerador_rolo.py`, rodado pelo
  `deploy.yml` a cada publicação (~13s para as 872 obras, ~144 MB). São
  derivados: **nunca** commitar `dist/rolo/`.
  - O nome do arquivo é o `id` do catálogo; os ids de elemento (`anchor-gn-1-1`,
    `marker-327a`) são os mesmos que `remarkBlockAnchors.ts` e
    `remarkMarkers.ts` calculam aqui. Não há tabela de conversão, de propósito.
    Se um dia essas regex divergirem, os links do app passam a apontar para o
    nada sem avisar — mexeu numa, confira a outra.
  - No rolo: botão "Ir para o app" na barra, logo depois de A+ (2026-12-17). O
    Google indexa os rolos, não o app; o botão leva quem chega pela busca a
    `#/livro/<id>` (no índice e nas coleções, à biblioteca). `href_app()` no gerador.
    Logo abaixo da barra, um aviso acolhedor diz o que é o rolo (página
    simples, endereço que não muda, para buscador e IA) e chama quem veio ler
    para o app (`aviso_rolo()`; pedido do Διαφορεύς no mesmo dia).
  - No app: "Copiar link para IA" na ficha da obra (obra inteira) e um toque no
    número do versículo ou no marcador canônico (passagem exata). Ambos passam
    por `src/lib/rolo.ts`.

## Dicionários (desde 2026-12-05)

- Prateleira **Dicionários** na biblioteca (Grego: Middle Liddell, LSJ,
  Abbott-Smith, Wiktionary; Latim: Wiktionary). Abrem numa tela de consulta
  própria (`src/components/DicionarioView.tsx`, `src/lib/dicionarios.ts`), não
  no leitor: uma letra do LSJ tem 5 MB. Link: `#/dicionario/<id>/<lema>`.
- **Folhear (pedido do Διαφορεύς, 2026-12-06):** sem palavra em mente, toca-se
  a letra (botões na tela ou o sumário Ξ), depois o grupo de duas letras (λο…),
  e a lista de palavras; o verbete aberto tem ← anterior / próximo →. A busca
  continua por cima. Ele esperava abrir "como livro, letra = capítulo": a tela
  de só busca o confundiu.
- `public/dicionarios/` é **CÓPIA** (N56), fora de `public/livros` de propósito
  (o portão e o rolo não a veem). Fonte: `C:\Claude\dicionarios-grego` e
  `C:\Claude\dicionarios-latim`. Para atualizar:
  `node scripts/dicionarios/espalhar.mjs <dicionarios-grego> <dicionarios-latim>`.
- **Decisão do Διαφορεύς:** baixam para offline junto com os livros (precache do
  `globPatterns`), sem botão à parte nem carga por letra sob demanda. Cada
  arquivo tem de ficar abaixo de 8 MiB (o script barra).
- Crédito e licença de cada dicionário ficam à vista no pé da tela (CC BY-SA
  pede atribuição; Wiktionary, link para a página de cada palavra).

## Portão do acervo (desde 2026-09-29)

- **O front matter tem uma norma só:** `scripts/acervo/frontmatter.schema.json`.
  Campos e valores em inglês; campo desconhecido fica ausente, nunca `null`.
- **Todo commit que toca `public/livros/` passa pelo portão**
  (`scripts/acervo/portao_acervo.py`, chamado pelo `.githooks/pre-commit`;
  ativar uma vez por clone com `git config core.hooksPath .githooks`; o arquivo
  precisa do bit de execução NO GIT — no Windows ele não aparece, mas num clone Linux sem
  ele o git ignora o gancho calado; o deploy confere). O deploy
  roda o mesmo portão com `--completo` antes de construir.
- **O que ele barra:** id publicado que some (LEI 6: obra, `anchor-…`,
  `marker-…`, registrados em `scripts/acervo/publicados/`); arquivo que piora
  contra a norma (base em `scripts/acervo/base_validacao.tsv`, que só desce);
  arquivo novo com qualquer erro.
- **Nunca editar à mão** `publicados/` nem `base_validacao.tsv`: o portão os
  atualiza e os põe no commit.
- **Apelidos (LEI 6):** um id publicado que sai do texto vive em
  `public/livros/_apelidos/<id>.json` (`{"marker-216": "marker-216a"}`). O
  rolo emite o id antigo, vazio, antes do elemento novo; o app o consulta
  quando um link de passagem não acha o alvo (`resolverPorApelido`); o
  portão aceita id publicado com apelido válido. Apagar um apelido barra o
  commit. Primeiros 496: os `marker-N` falsos que o rolo dava às notas até
  2026-09-29 (hoje a chamada de nota tem id próprio, `nota-ref-N`).
- **Sintaxe do corpo (revista 2026-09-30):** `public/livros/` É o acervo (D1: o app
  é a verdade) e aceita `>` (citação, assinatura `> Ὁ Διαφορεύς παρῆν`, interlinear),
  `[[wikilink]]` (personagens) e `![]()`, como manda o formato comum do
  ecossistema (NORMAS N7, versão 3, 2026-09-30). O app ainda não desenha imagem
  (`{{img:id}}`, `![]()`): é trabalho a fazer, não proibição.
  Tabela GFM entrou na norma em 2026-10-29 (N7 v7; a C06 saiu do portão).
  Fora da norma: `==realce==`, HTML/XML, `null`.
- **A marca de página `<!-- pa:pagina N -->` passa no portão (2026-10-13):** é o
  molde do ecossistema para a página da edição de origem — o Conversor e o
  Corretor a escrevem, o Gerador a desenha como `[p. 01]`. Vem sozinha na linha,
  no meio do parágrafo ou colada na palavra (`pala<!-- pa:pagina 02 -->vra`): é o
  ponto exato da virada. O motor e o rolo não a mostram. É a única exceção da
  regra C02; qualquer outro comentário ou tag continua barrado. **N é a página
  do fac-símile (PDF), contada da capa — nunca o fólio impresso** (NORMAS N80).
- **Nunca** publicar texto das publicações das Testemunhas de Jeová (decisão do Διαφορεύς;
  a ficha antiga do personagem Davi foi retirada por isso em 2026-09-30).
- **Marcador canônico:** `MARKER_RE` (src/motor/remarkMarkers.ts, cópia do motor cuja
  fonte é `C:\Claude\parser\motor\`; única no app) e `RX_MARCADOR` (gerador_rolo.py) são idênticos e aceitam quantos níveis
  a tradição tiver (`[1.1.1]`). Mexeu num, mexa no outro.
- Plano e decisões: `C:\Claude\Saneamento\` (Proposta, FASE0_NORMAS, CONTINUAR_AQUI).

## Botões flutuantes e painéis fixos (SAFIL 2026)

- **Nada fixo no canto de um painel fixado.** O botão de voz (`.tts`) mora no
  canto direito, que é o canto do Sumário fixado (camada 40 contra 25): com o
  Sumário fixado ele anda para a beira do texto (`body[data-fixo-dir] .tts`).
  Visto ao vivo na SAFIL 2026: o botão estava lá, por baixo do painel.
- **Dois painéis só onde cabem dois** (70rem). O alfinete já impedia; o estado
  guardado não: fixados num monitor largo e abertos numa janela menor, os dois
  apareciam e a barra transbordava (o Ξ ia para baixo do Sumário). Agora, onde
  só cabe um, o Sumário fica e a Biblioteca cede, sem perder o alfinete.
- **Conferência**: em 375, 768, 820, 1024, 1130 e 1440 px, letra padrão e 48 px,
  com os dois painéis guardados como fixados, Φ · A− · A+ · Ξ e o botão de voz
  respondem ao clique (`elementFromPoint` no centro de cada um) e a página não
  rola para o lado. Mexeu em painel, barra ou botão flutuante: refaça.

## Leitura em voz alta no iPhone (decidido em 2026-11-06)

- Uma página não sabe se a chave de silencioso do iPhone está ligada, e com ela
  ligada a leitura pode não tocar nada, sem erro. **Decisão:** em iPhone/iPad,
  ao tocar Ouvir, o painel de voz mostra "🔇 Sem som? Confira se o aparelho não
  está no modo silencioso" (ícone e palavra, nunca só cor).
- Onde existe `navigator.audioSession` (Safari 17+), a leitura pede o tipo
  `playback` ao começar e devolve `auto` ao parar. **Testado no iPhone do Bruno
  em 2026-11-06: não faz a voz sintética tocar no silencioso** — muda com a
  chave ligada, fala no instante em que ela é desligada. É limitação do iOS
  (`speechSynthesis` segue a chave por conta própria): o aviso fica.
- Bluetooth, mesmo dia: no iPhone, fone com microfone recebeu a voz. No
  notebook Windows com caixa Bluetooth ligada, a voz saiu pelos alto-falantes
  do PC. Uma página não escolhe para onde vai a voz sintética (não há
  `setSinkId` para `speechSynthesis`): quem decide é o sistema.
  **Confirmado no mesmo dia:** a mesma leitura com uma voz "(online)" saiu na
  caixa. As vozes online tocam pelo navegador (mesma saída do vídeo); as
  instaladas no Windows tocam pelo serviço de fala do sistema, que tem saída
  própria — Painel de Controle → Fala → Conversão de Texto em Fala → Saída de
  Áudio. O conserto para as vozes instaladas é lá, não no app.
- O app não usa microfone (`getUserMedia`) em lugar nenhum: essa causa do
  "som de telefone" no Bluetooth está descartada.
- **Edge offline não fala (visto em 2026-11-07).** No app instalado pelo Edge,
  no Windows, sem internet, nem as vozes instaladas (Maria, Daniel) falam: o
  Edge dá cada trecho por terminado na hora, sem disparar `start` nem `error`.
  Desde então o `TtsControl` conta como falha um `end` sem `start` em menos de
  150 ms; três seguidas param a leitura e o painel diz qual voz falhou.
  **Confirmado no mesmo dia:** no mesmo notebook, offline, o Chrome fala com
  essas vozes. A falha é do Edge, não do app nem das vozes; por isso, no Edge
  sem internet, o aviso de falha aponta o Chrome (`ehEdge()` + `navigator.onLine`).
- **Ideia registrada (2026-11-07): motor de voz próprio, offline.** Embutir no
  app um sintetizador que não dependa do navegador (ex.: eSpeak-ng em WASM).
  Voz mais robótica que as do sistema e alguns MB a mais, mas fala sem
  internet em qualquer navegador e tem vozes de grego antigo e latim, que hoje
  são puladas ou lidas com fonética emprestada. Decisão de projeto, não feita.

## Ditado (a fala vira texto, 2026-12-29)

- Microfone no editor (Novo texto e Editar), na pesquisa da biblioteca, na busca
  no texto e no Localizar do editor. Motor: `src/lib/ditado.ts`; botão e recado:
  `src/components/Ditado.tsx`. É o reconhecimento de voz do navegador, sem
  biblioteca: **quem transcreve é o fabricante** (Google, Microsoft, Apple), em
  geral com internet. O primeiro uso diz isso na tela; o app não vê o áudio.
- **Fora dos dicionários de propósito:** não há reconhecimento de grego antigo
  nem de latim.
- Onde o navegador não oferece a API, o botão não aparece. No iPhone há sessões
  que ficam mudas sem avisar (bugs.webkit.org 321436): após 15 s sem palavra
  nenhuma, o recado aponta o microfone do teclado.
- No Android cada fala é uma sessão (`continuous` desligado, para não repetir
  palavras), reaberta sozinha.
- **No editor o ditado só acaba no Parar** (pedido do Διαφορεύς, 2026-12-28:
  pensar em voz alta), ou ao salvar, sair do editor ou esconder a página. Após
  30 s de silêncio a sessão é trocada por outra, sem desligar. Na pesquisa, uma
  fala e fecha.
- A tela não apaga com o leitor aberto (`useWakeLock`, no `Reader`, que segue
  montado sob o editor): apagada, o ditado pararia.
- Ligar o ditado cala a leitura em voz alta (`EVENTO_DITADO`).

## Documentos

- `docs/SPEC.md` — especificação consolidada (fonte: briefs do vault + decisões de 2026-07-02)
- `docs/COMO_EDITAR.md` — guia de edição para o dono do corpus
- Manual do corpus: `_META/CONVENCOES.md` no vault Segundo Cérebro (formato dos arquivos que o app consome)

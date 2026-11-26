// Teste da interface contra a API real (rode seed_server.py antes). Uso: node tests/test_ui.js
const fs = require('fs'), vm = require('vm'), path = require('path');
const base = `http://127.0.0.1:${fs.readFileSync('/tmp/porta_ui.txt', 'utf8').trim()}`;
const html = fs.readFileSync(path.join(__dirname, '../muppi/ui/index.html'), 'utf8');
const js = html.match(/<script>([\s\S]*?)<\/script>/)[1];
const coringa = () => new Proxy(function () {}, { get: (t, k) => k === Symbol.toPrimitive ? () => '' : k === 'length' ? 0 : k === 'value' ? '' : k === 'dataset' ? {} : coringa(), apply: () => coringa(), set: () => true, construct: () => coringa() });
const doc = coringa(); doc.querySelectorAll = () => []; doc.addEventListener = () => {};
const ctx = vm.createContext({ document: doc, window: { addEventListener() {} }, console, Date, URL, URLSearchParams, Blob, Math, JSON, Promise, Map, Set, Array, Object, String, Number, RegExp, Error, encodeURIComponent,
  location: { search: '?t=tok', hash: '#/inicio' }, setTimeout: () => 0, clearTimeout() {}, setInterval: () => 0, clearInterval() {}, fetch: (p, o) => fetch(base + p, o) });
vm.runInContext(js, ctx);
const run = c => vm.runInContext(c, ctx);
let falhas = 0; const ok = (c, m) => { console.log(c ? 'OK   ' : 'FALHA', m); if (!c) falhas++; };
const limpo = h => !/undefined|NaN|\[object|null</.test(h);
(async () => {
  let h = await run('pgInicio()'); ok(limpo(h) && h.includes('Sua semana') && /▲|▼/.test(h), 'Início: frase, LEDs e bloco "Sua semana" com setas');
  ok(!h.includes('<script>alert') && !h.includes('<img src=x'), 'Início: conteúdo malicioso escapado');
  h = await run('pgBiblioteca()'); ok(h.includes('id="f-genero"') && h.includes('id="f-regiao"') && h.includes('Rock (6)') && h.includes('Asiática'), 'Biblioteca: filtros de gênero e origem com contagem');
  run('S.filtro="musica"; S.q=""; S.genero="Rock"'); await run('carregarBib()'); ok(run('S.bib').length === 6 && run('S.bib').every(f => f.genero === 'Rock'), 'filtro por gênero');
  run('S.genero=""; S.regiao="Asiática"'); await run('carregarBib()'); ok(run('S.bib').length === 4, 'filtro por origem (asiática)');
  run('S.regiao=""'); await run('carregarBib()'); const lista = run('htmlListaBib(S.bib, "x")');
  ok(lista.includes('selo cat') && lista.includes('selo reg') && limpo(lista), 'linhas mostram selos de gênero e origem');
  ok(!lista.includes('<img src=x') && lista.includes('&lt;img src=x'), 'gênero malicioso escapado nos selos');
  h = await run('pgHistorico()'); ok(h.includes('data-a="hist-del"') && limpo(h), 'Histórico: botão de apagar em cada reprodução');
  h = await run('pgParaVoce()'); ok(h.includes('Playlists sugeridas') && h.includes('sug-criar') && h.includes('Seus gêneros') && limpo(h), 'Para você: sugestões, insights e gêneros');
  h = await run('pgConfig()'); ok(h.includes('atalho-alterar') && h.includes('overlay_opacidade') && h.includes('cfg-chave') && h.includes('Sobre o MUppi') && limpo(h), 'Configurações: overlay, atalhos, IA, sobre');
  ok(!h.includes('sk-segredo-123'), 'chave da API não aparece na tela');
  ok(h.includes('Outro programa já usa essa combinação'), 'avisa quando o Windows recusa um atalho');
  ok((h.match(/data-a="atalho-alterar"/g) || []).length === 12, 'um campo de atalho para cada uma das 12 ações');
  h = await run('pgPlaylists()'); ok(h.includes('Treino pesado') && limpo(h), 'Playlists');
  h = await run('pgVideos()'); ok(h.includes('Minecraft') && limpo(h), 'Outros vídeos');

  // modal de faixa (tipo + categoria) não pode lançar erro
  await run('modalTipo(1)'); ok(true, 'modal de tipo e categoria monta sem erro');
  const f = await run('api("faixa/1")'); ok(f.genero === 'Rock' && f.regiao === 'Ocidental' && f.cat_fonte === 'regras', 'detalhe da faixa traz gênero, origem e fonte');

  // karaokê
  run('agora = {ativo: true, faixa_id: 1, tocando: true, pos: 25, dur: 200, ts: Date.now() / 1000}');
  await run('abrirKaraoke(1)'); ok(run('K.linhas.length') === 12 && run('K.trad.length') === 12 && run('K.seguindo') === true, 'karaokê carrega letra e tradução e segue a faixa tocando');
  run('K.atraso = 0; sincronizarKaraoke(true)'); ok(run('K.idx') === 2, `karaokê destaca a linha certa aos 25 s (linha ${run('K.idx')})`);
  run('K.atraso = 5; sincronizarKaraoke(true)'); ok(run('K.idx') === 3, 'ajuste de +5 s adianta a linha');
  run('agora = {ativo: true, faixa_id: 99, tocando: true, pos: 25, dur: 200, ts: Date.now() / 1000}; K.atraso = 0; sincronizarKaraoke(true)'); ok(run('K.seguindo') === false, 'tocando outra faixa: karaokê vira leitura estática');
  run('pintarKaraoke()'); ok(true, 'renderização das linhas sem erro');

  // v1.0.1: origem da letra, correção manual, visualizador, créditos
  ok(run('K.origem && K.origem.artista') === 'Banda 0' && run('K.conf') === 'alta' && run('K.fonteTrad').startsWith('Google'), 'karaokê guarda a origem da letra, a confiança e a fonte da tradução');
  run('atualizarRodapeKaraoke(); pintarFerrKaraoke();'); ok(true, 'rodapé com a origem da letra e barra com "Letra errada?" montam sem erro');
  await run('modalLetras(1)'); ok(true, 'lista de letras alternativas monta sem erro');
  await run('abrirKaraoke(1, true)'); ok(run('K.linhas.length') === 12, '"Buscar de novo" recarrega a letra');
  const cfg = await run('pgConfig()');
  ok(cfg.includes('Visualizador de som') && cfg.includes('overlay_viz_modo') && cfg.includes('overlay_viz_cor') && cfg.includes('Cor da capa'), 'Configurações: visualizador (fonte e cor)');
  ok(cfg.includes('Captura de áudio indisponível') && cfg.includes('animação simulada'), 'avisa quando a captura de áudio não funciona e usa a animação simulada');
  ok(cfg.includes('nada é gravado, salvo ou enviado'), 'explica que o áudio não é gravado nem enviado');
  ok(cfg.includes('overlay_letra_estimada') && cfg.includes('ia_traducao') && cfg.includes('letras-limpar'), 'Configurações: letras estimadas, tradução por IA e limpar cache de letras');
  ok(cfg.includes('Filippe Oliveira') && cfg.includes('1.0.1') && cfg.includes('vibe coding'), 'Sobre: versão 1.0.1 e crédito a Filippe Oliveira com o Claude');
  ok(!cfg.includes('sk-segredo-123') && limpo(cfg), 'configurações sem vazar a chave e sem undefined');

  // utilidades
  const c = run(`comboDoEvento({ctrlKey:true, altKey:true, shiftKey:false, metaKey:false, code:'KeyM'})`); ok(c.mods.join('+') === 'Ctrl+Alt' && c.t === 'M', 'captura de atalho: Ctrl+Alt+M');
  ok(run(`comboDoEvento({ctrlKey:true, code:'ArrowLeft'})`).t === 'Left' && run(`comboDoEvento({ctrlKey:true, code:'F5'})`).t === 'F5' && run(`comboDoEvento({ctrlKey:true, code:'NumpadAdd'})`).t === null, 'captura de teclas especiais e rejeição de teclas sem suporte');
  ok(run('temaEfetivo("claro")') === 'claro' && run('temaEfetivo("escuro")') === 'escuro', 'tema claro/escuro');
  ok(!/Music Hub/.test(html), 'nome antigo removido da interface');
  console.log(falhas ? `\n${falhas} FALHA(S)` : '\nTudo certo'); process.exit(falhas ? 1 : 0);
})().catch(e => { console.log('ERRO', e); process.exit(2); });

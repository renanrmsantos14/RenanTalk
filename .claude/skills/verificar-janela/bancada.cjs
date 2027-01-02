#!/usr/bin/env node
// Bancada de prova da janela de configurações: abre app/ui/index.html no Chromium headless com um Tauri simulado.
// Uso: node .claude/skills/verificar-janela/bancada.cjs prints <pasta> [--prefixo antes] [--tema claro|escuro]
//        [--so inicio,aju,pal-regras]
//      node .claude/skills/verificar-janela/bancada.cjs roteiro   (comandos e corpos; ver roteiro.cjs)
// Roteiros: const {abrir, abrirAntigo} = require('./.claude/skills/verificar-janela/bancada.cjs')
// Forçar situações: abrir({dados: {chave: ''}}) troca dados fictícios (memoria, historico, aba...);
// abrir({respostas: {salvar_ajustes: {ok: false, erro: '...'}}}) troca a resposta de um comando.
// A resposta 'rejeitar' faz o comando falhar (backend caído); window.__forcadas muda isso com a tela aberta.
// abrir({atrasos: {inicio: 2500}}) segura a resposta; `esperar: false` devolve a tela ainda carregando.
// abrir({agente: LINUX}) mostra a tela como no Linux.
'use strict';
const fs = require('fs');
const path = require('path');
const {pathToFileURL} = require('url');
const {chromium} = require('playwright');

// ---------- o que muda quando a tela muda ----------
const TELA = path.resolve(__dirname, '../../../app/ui/index.html');
// um print por seção e um por grupo: nome do arquivo → [seção, id do grupo]
const PRINTS = {
  inicio: ['inicio'], hist: ['hist'], pal: ['pal'], 'pal-regras': ['pal', 'g-regras'], esc: ['esc'], ata: ['ata'],
  'aju-som': ['aju', 'som'], 'aju-apar': ['aju', 'apar'], 'aju-cel': ['aju', 'cel'], 'aju-key': ['aju', 'key'],
  'aju-sob': ['aju', 'sob'],
};
const SELETORES = {
  botao: aba => `nav button[data-p="${aba}"]`,
  painelAtivo: aba => `.pane#${aba}.on`,
};
const LARGURA = 800, ALTURA = 580;

// ---------- dados fictícios ----------
const DADOS = {
  versao: '1.0.0',
  chave: 'gsk_••••••••••x4Kq',
  memoria: 48,
  aba: 'inicio',
  vocab: ['Betinhos', 'Betinhos Executive Service', 'Dataverse', 'Power Apps', 'Power Automate', 'Power BI',
    'SharePoint', 'RD Station', 'WebResource', 'Teams', 'WhatsApp', 'Guarulhos'],
  // dias: há quantos dias foi o ditado (0 = hoje)
  historico: [
    {dias: 0, hora: '14:32', app: 'outlook', modo: 'formal', dur: 5.8,
      texto: 'Reunião com a diretoria às dez, levar o orçamento da van executiva.'},
    {dias: 0, hora: '11:05', app: 'whatsapp', modo: 'whatsapp', dur: 5.1,
      texto: 'Ligar para o motorista do aeroporto e confirmar o desembarque das 16h.'},
    {dias: 0, hora: '09:48', app: 'code', modo: 'literal', dur: 6.0,
      texto: 'Trocar o filtro de escalas para buscar também pelo nome do passageiro.'},
    {dias: 0, hora: '09:12', app: 'outlook', modo: 'formal', dur: 4.9,
      texto: 'Bom dia, segue a cotação atualizada para o evento de janeiro.'},
    {dias: 1, hora: '17:40', app: 'whatsapp', modo: 'whatsapp', dur: 3.6,
      texto: 'O passageiro chega pelo Santos Dumont, avisar o motorista da Sprinter.'},
    {dias: 1, hora: '15:02', app: 'olk', modo: 'formal', dur: 4.2,
      texto: 'Prezados, confirmo o transfer de quinta-feira às sete da manhã.'},
    {dias: 1, hora: '10:20', app: 'code', modo: 'literal', dur: 2.8,
      texto: 'Revisar o relatório de despesas antes de publicar.'},
  ],
  // do mais antigo até hoje; soma = semana (2.846), o último = hoje (412)
  palavrasPorDia: [512, 388, 0, 640, 471, 423, 412],
  faladoSemana_s: 1120,
  sugestoes: [
    {termo: 'Santos Dumont', motivo: 'frequencia', contagem: 6},
    {termo: 'Sprinter', motivo: 'frequencia', contagem: 5},
    {termo: 'Tenaris', motivo: 'frequencia', contagem: 5},
  ],
  regras: [
    {quando: 'meu email', escreva: 'contato@exemplo.com'},
    {quando: 'minha assinatura', escreva: 'Atenciosamente,\\nEquipe de atendimento'},
  ],
  ajustes: {
    volume: 60, volume_outros: 30, microfone: '', idioma: 'pt',
    atalho_ditar: 'ctrl+win', atalho_colar: 'alt+win+v', atalho_traduzir: 'shift+win', atalho_corrigir: 'alt+win+c',
    atalhos_desligados: [],
    modo: 'literal', modos_apps: {code: 'literal', olk: 'formal', outlook: 'formal', whatsapp: 'whatsapp'},
    luz: {ligada: true, cor: 'azul', espessura: 'media', posicao: 'embaixo'},
    comandos: {
      nova_linha: true, ponto_final: true, virgula: true, interrogacao: true, abre_parenteses: true,
      fecha_parenteses: true, enter: false,
    },
    tema: 'sistema', notificacoes: true, abaixar_outros: false, microfone_pronto: false,
    microfone_pc: true, microfone_ouvir: false, microfone_ouvir_saida: '',
  },
  dispositivos: [{nome: 'Microfone (USB Audio Device)', padrao: true}, {nome: 'Headset (Bluetooth)', padrao: false}],
  saidas: ['Alto-falantes (Realtek Audio)', 'Fones (USB Audio Device)'],
  offline: {pronto: false, baixando: false, progresso: 0, erro: '', tamanho_mb: 55, sem_motor: false},
};

// Roda DENTRO da página (é serializada pelo addInitScript): não pode usar nada de fora além de `dados`.
function simulacao({dados, forcadas, atrasos}) {
  const copia = v => JSON.parse(JSON.stringify(v === undefined ? null : v));
  const pad = n => String(n).padStart(2, '0');
  const diaIso = atras => {
    const d = new Date();
    d.setDate(d.getDate() - atras);
    return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
  };
  const palavras = t => t.split(/\s+/).filter(Boolean).length;
  const s = copia(dados);
  s.historico = s.historico.map((h, i) => ({
    id: s.historico.length - i, criado_em: `${diaIso(h.dias)}T${h.hora}:00`, texto: h.texto, original: h.texto,
    app: h.app, modo: h.modo, idioma: 'pt', duracao_s: h.dur, palavras: palavras(h.texto), editado: false,
  }));
  let qrSerie = 0;
  // desenho com cara de QR (não é lido por câmera)
  const qr = () => {
    const n = 29;
    let blocos = '';
    for (let y = 0; y < n; y++) {
      for (let x = 0; x < n; x++) {
        const canto = (x < 8 && y < 8) || (x >= n - 8 && y < 8) || (x < 8 && y >= n - 8);
        if (!canto && (x * 7 + y * 13 + x * y + qrSerie) % 5 < 2) blocos += `M${x} ${y}h1v1h-1z`;
      }
    }
    for (const [x, y] of [[0, 0], [n - 7, 0], [0, n - 7]]) {
      blocos += `M${x} ${y}h7v7h-7zM${x + 1} ${y + 1}v5h5v-5zM${x + 2} ${y + 2}h3v3h-3z`;
    }
    return 'data:image/svg+xml,' + encodeURIComponent(
      `<svg xmlns="http://www.w3.org/2000/svg" viewBox="-3 -3 ${n + 6} ${n + 6}" width="196" height="196">`
      + `<path fill="#000" d="${blocos}"/></svg>`);
  };
  const hojeBr = () => diaIso(0).split('-').reverse().join('/');

  // Uma resposta por comando do Tauri.
  const respostas = {
    estado: () => ({
      versao: s.versao, vocab: s.vocab, limite: 600, chave: s.chave, memoria: s.memoria,
      ditados_hoje: s.historico.filter(h => h.criado_em.startsWith(diaIso(0))).length,
      verificacao: `${hojeBr()} 08:00 · em dia`, aba: s.aba,
    }),
    ajustes: () => ({ajustes: s.ajustes, dispositivos: s.dispositivos}),
    salvar_ajustes: ({valores}) => {
      const {luz, comandos, ...resto} = valores;
      Object.assign(s.ajustes, resto);
      if (luz) Object.assign(s.ajustes.luz, luz);
      if (comandos) Object.assign(s.ajustes.comandos, comandos);
      return {ok: true};
    },
    salvar_vocab: ({termos}) => { s.vocab = termos; return {ok: true}; },
    salvar_chave: ({chave}) => {
      if (!chave.startsWith('gsk_')) return {ok: false, erro: 'A chave da Groq começa com gsk_.'};
      s.chave = chave.slice(0, 4) + '•'.repeat(10) + chave.slice(-4);
      return {ok: true, chave: s.chave};
    },
    inicio: () => {
      const vazio = !s.historico.length;
      const dias = s.palavrasPorDia.map(
        (n, i) => ({dia: diaIso(s.palavrasPorDia.length - 1 - i), palavras: vazio ? 0 : n}));
      const semana = dias.reduce((t, d) => t + d.palavras, 0);
      const u = s.historico[0];
      return {
        ok: true, vazio, hoje: dias[dias.length - 1].palavras, semana,
        poupado_s: Math.max(0, Math.round(semana / 40 * 60 - s.faladoSemana_s)), dias,
        ultimo: u ? {id: u.id, criado_em: u.criado_em, texto: u.texto, app: u.app} : null,
        sugestoes: s.sugestoes.filter(g => !s.vocab.some(v => v.toLowerCase() === g.termo.toLowerCase())),
      };
    },
    sugestao_resolver: ({termo, acao}) => {
      s.sugestoes = s.sugestoes.filter(g => g.termo !== termo);
      if (acao !== 'aceitar') return {ok: true, vocab: s.vocab};
      if (!s.vocab.some(v => v.toLowerCase() === termo.toLowerCase())) s.vocab.push(termo);
      return {ok: true, vocab: s.vocab};
    },
    historico_listar: ({busca}) => ({
      ok: true, itens: s.historico.filter(h => h.texto.toLowerCase().includes((busca || '').toLowerCase())),
    }),
    historico_editar: ({id, texto}) => {
      const h = s.historico.find(x => x.id === id);
      if (h) Object.assign(h, {texto, palavras: palavras(texto), editado: true});
      return {ok: !!h};
    },
    historico_excluir: ({id}) => {
      const antes = s.historico.length;
      s.historico = s.historico.filter(x => x.id !== id);
      return {ok: s.historico.length < antes};
    },
    historico_apagar_tudo: () => { s.historico = []; s.sugestoes = []; return {ok: true}; },
    substituicoes_ler: () => ({ok: true, regras: s.regras}),
    substituicoes_salvar: ({regras}) => { s.regras = regras; return {ok: true}; },
    offline_estado: () => {
      const o = s.offline;
      if (o.baixando) {
        o.progresso = Math.min(1, o.progresso + .25);
        if (o.progresso >= 1) Object.assign(o, {baixando: false, progresso: 0, pronto: true});
      }
      return o;
    },
    offline_baixar: () => { Object.assign(s.offline, {baixando: true, progresso: 0, erro: ''}); return {ok: true}; },
    mic_estado: () => {
      const ativo = s.ajustes.microfone_pc;
      return {
        suportado: true, ativo, ouvir: s.ajustes.microfone_ouvir, ouvindo: false,
        estado: ativo ? 'aguardando' : 'desligado', detalhe: '', qr: ativo ? qr() : '', nivel: 0, desde: 0,
        saida: s.ajustes.microfone_ouvir_saida, saidas: s.saidas,
      };
    },
    mic_nova_chave: () => { qrSerie++; return {ok: true}; },
    atualizar: () => ({situacao: 'em_dia', detalhe: ''}),
    abrir: () => ({ok: true}),
    mostrar: () => null,
    fechar: () => null,
  };

  window.__chamadas = [];
  window.__forcadas = forcadas;
  window.__TAURI__ = {core: {invoke: async (comando, corpo) => {
    window.__chamadas.push({comando, corpo: copia(corpo || {})});
    if (comando in atrasos) await new Promise(ok => setTimeout(ok, atrasos[comando]));
    if (forcadas[comando] === 'rejeitar') throw 'rejeitado pela bancada: ' + comando;
    if (comando in forcadas) return copia(forcadas[comando]);
    if (!respostas[comando]) {
      console.error('bancada: comando sem resposta simulada: ' + comando);
      throw new Error('comando desconhecido: ' + comando);
    }
    return copia(respostas[comando](copia(corpo || {})));
  }}};
}

// Espera fontes e animações finitas acabarem.
async function assentar(pagina) {
  await pagina.evaluate(() => document.fonts.ready.then(() => null));
  await pagina.waitForTimeout(350);
  await pagina.waitForFunction(() => document.getAnimations()
    .every(a => a.playState !== 'running' || a.effect.getComputedTiming().iterations === Infinity));
}

// a tela decide por ele entre a barra (Windows) e a linha de luz (Linux); fixo para o roteiro valer em qualquer máquina
const WINDOWS = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/140.0 Safari/537.36';
const LINUX = 'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/605.1.15 Version/17.0 Safari/605.1.15';

async function abrir({
  tema = 'claro', largura = LARGURA, altura = ALTURA, dados = {}, respostas = {}, atrasos = {}, esperar = true,
  agente = WINDOWS,
} = {}) {
  const navegador = await chromium.launch();
  try {
    const pagina = await navegador.newPage({
      viewport: {width: largura, height: altura}, deviceScaleFactor: 2,
      colorScheme: tema === 'escuro' ? 'dark' : 'light', locale: 'pt-BR', timezoneId: 'America/Sao_Paulo',
      userAgent: agente,
    });
    const erros = [];
    pagina.on('console', m => { if (m.type() === 'error') erros.push('console: ' + m.text()); });
    pagina.on('pageerror', e => erros.push('pageerror: ' + e.message));
    await pagina.addInitScript(simulacao, {dados: {...DADOS, ...dados}, forcadas: respostas, atrasos});
    await pagina.goto(pathToFileURL(TELA).href);
    if (esperar) {
      // a tela chama "mostrar" quando terminou de desenhar a primeira aba
      await pagina.waitForFunction(() => window.__chamadas.some(c => c.comando === 'mostrar'), null, {timeout: 10000})
        .catch(e => { throw new Error(['a tela não terminou de carregar', ...erros, e.message].join('\n')); });
      await assentar(pagina);
    }
    return {navegador, pagina, erros, chamadas: () => pagina.evaluate(() => window.__chamadas)};
  } catch (e) {
    await navegador.close();
    throw e;
  }
}

// Modo antigo: sem Tauri, por HTTP, como app/configuracoes.py serve (sem as fontes).
async function abrirAntigo({tema = 'escuro', respostas = {}} = {}) {
  const navegador = await chromium.launch();
  try {
    const pagina = await navegador.newPage({
      viewport: {width: LARGURA, height: ALTURA}, colorScheme: tema === 'escuro' ? 'dark' : 'light',
    });
    const erros = [], pedidos = [];
    pagina.on('pageerror', e => erros.push('pageerror: ' + e.message));
    const padrao = {
      estado: {
        versao: DADOS.versao, vocab: ['Betinhos'], limite: 600, chave: '', memoria: null, ditados_hoje: 0,
        verificacao: '', aba: 'voc',
      },
      ping: {ok: true}, fim: {ok: true}, vocab: {ok: true}, chave: {ok: true, chave: DADOS.chave},
      atualizar: {situacao: 'em_dia', detalhe: ''}, abrir: {ok: true},
    };
    await pagina.route('http://janela.teste/**', rota => {
      const pedido = rota.request(), caminho = new URL(pedido.url()).pathname.slice(1);
      if (!caminho) return rota.fulfill({contentType: 'text/html', body: fs.readFileSync(TELA, 'utf8')});
      if (!caminho.startsWith('api/')) return rota.fulfill({status: 404, body: ''});
      const nome = caminho.slice(4), r = {...padrao, ...respostas}[nome];
      pedidos.push({rota: nome, metodo: pedido.method(), corpo: JSON.parse(pedido.postData() || 'null')});
      return r ? rota.fulfill({json: r}) : rota.fulfill({status: 404, contentType: 'text/plain', body: 'erro'});
    });
    await pagina.goto('http://janela.teste/');
    await assentar(pagina);
    return {navegador, pagina, erros, chamadas: async () => pedidos};
  } catch (e) {
    await navegador.close();
    throw e;
  }
}

async function prints(args) {
  const uso = 'uso: bancada.cjs prints <pasta> [--prefixo antes] [--tema claro|escuro] [--so aba1,aba2] | roteiro';
  const [modo, pasta, ...resto] = args;
  const op = {prefixo: 'tela', tema: 'claro', so: ''};
  for (let i = 0; i < resto.length; i += 2) {
    const nome = resto[i].replace(/^--/, '');
    if (!(nome in op) || resto[i + 1] === undefined) throw new Error(uso);
    op[nome] = resto[i + 1];
  }
  if (modo !== 'prints' || !pasta || !['claro', 'escuro'].includes(op.tema)) throw new Error(uso);
  // "--so aju" vale por todos os grupos de Ajustes; "--so pal-regras" por um só
  const pedidos = op.so ? op.so.split(',') : [];
  const estranhos = pedidos.filter(p => !Object.keys(PRINTS).some(n => n === p || PRINTS[n][0] === p));
  if (estranhos.length) throw new Error('aba desconhecida: ' + estranhos.join(', '));
  const nomes = Object.keys(PRINTS).filter(n => !op.so || pedidos.includes(n) || pedidos.includes(PRINTS[n][0]));

  fs.mkdirSync(pasta, {recursive: true});
  const {navegador, pagina, erros} = await abrir({tema: op.tema});
  const falhas = [];
  try {
    for (const nome of nomes) {
      const [aba, grupo] = PRINTS[nome];
      // aba ou grupo escondido = resposta simulada no formato errado
      if (!await pagina.locator(SELETORES.botao(aba)).isVisible()) {
        falhas.push(`aba "${aba}" escondida ou ausente`);
        continue;
      }
      await pagina.click(SELETORES.botao(aba));
      await pagina.waitForSelector(SELETORES.painelAtivo(aba));
      if (grupo) {
        if (!await pagina.locator('#' + grupo).isVisible()) { falhas.push(`grupo "${grupo}" escondido`); continue; }
        await pagina.evaluate(id => document.getElementById(id).scrollIntoView({block: 'start'}), grupo);
      }
      await pagina.mouse.move(LARGURA - 4, 4);  // fora de qualquer controle: sem hover no print
      await assentar(pagina);
      const arq = path.join(pasta, `${op.prefixo}-${nome}${op.tema === 'escuro' ? '-escuro' : ''}.png`);
      await pagina.screenshot({path: arq});
      console.log('print ' + arq);
    }
  } finally {
    await navegador.close();
  }
  const problemas = [...falhas, ...erros];
  console.log(problemas.length ? 'ERROS:\n' + problemas.join('\n') : 'sem erro de console nem pageerror');
  if (problemas.length) process.exitCode = 1;
}

module.exports = {abrir, abrirAntigo, DADOS, LINUX};

if (require.main === module) {
  const args = process.argv.slice(2);
  const rodar = args[0] === 'roteiro' ? require('./roteiro.cjs') : () => prints(args);
  rodar().catch(e => { console.error(e.message); process.exitCode = 1; });
}

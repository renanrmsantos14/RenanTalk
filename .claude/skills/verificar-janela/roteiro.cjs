// `bancada.cjs roteiro`: uma ação por tipo de gravação, conferindo comando e corpo (Tauri simulado).
// Não repete as validações do Rust nem olha pixel: prova o que a tela manda e o que faz com a resposta.
'use strict';
const assert = require('assert/strict');
const {AsyncLocalStorage} = require('async_hooks');
const {abrir, abrirAntigo, DADOS, LINUX} = require('./bancada.cjs');

const pausa = ms => new Promise(r => setTimeout(r, ms));
const chamados = new Set();
const parteAtual = new AsyncLocalStorage();  // as partes rodam juntas: cada uma lembra o seu passo
const passo = nome => { parteAtual.getStore().passo = nome; console.log('· ' + nome); };
// os 2 cliques da confirmação, com a espera que o 2º exige
async function confirmar(pagina, seletor) {
  await pagina.click(seletor);
  await pausa(600);
  await pagina.click(seletor);
}
// espera a mensagem aparecer e a devolve
async function mensagem(pagina, seletor) {
  await pagina.waitForFunction(s => document.querySelector(s).textContent, seletor);
  return pagina.textContent(seletor);
}

// Abre a tela, roda o roteiro e exige console limpo no fim.
async function na(dados, roteiro, respostas = {}, opcoes = {}) {
  const tela = await abrir({tema: 'escuro', dados, respostas, ...opcoes});
  const {pagina} = tela;
  const corpos = async comando => (await tela.chamadas()).filter(c => c.comando === comando).map(c => c.corpo);
  // o corpo da última chamada é o esperado, e ela aconteceu `vezes` vezes
  const gravou = async (comando, corpo, vezes = 1) => {
    for (let i = 0; i < 40 && (await corpos(comando)).length < vezes; i++) await pausa(50);
    const todos = await corpos(comando);
    assert.equal(todos.length, vezes, `${comando}: esperava ${vezes} chamada(s), houve ${todos.length}`);
    assert.deepEqual(todos.at(-1), corpo, `corpo de ${comando}`);
  };
  const selo = id => pagina.waitForSelector(id + '.on', {state: 'attached', timeout: 2000});
  const texto = seletor => pagina.textContent(seletor);
  try {
    await roteiro({pagina, corpos, gravou, selo, texto});
    assert.deepEqual(tela.erros, [], 'erros de console');
    (await tela.chamadas()).forEach(c => chamados.add(c.comando));
  } finally {
    await tela.navegador.close();
  }
}

const inicioEHistorico = () => na({}, async ({pagina, corpos, gravou, texto}) => {
  passo('carga: estado, ajustes e início sem corpo');
  for (const c of ['estado', 'ajustes', 'inicio']) assert.deepEqual((await corpos(c))[0], {}, c);
  passo('Início: aceitar sugestão');
  await pagina.click('[aria-label="Aceitar Santos Dumont"]');
  await gravou('sugestao_resolver', {termo: 'Santos Dumont', acao: 'aceitar'});

  passo('Histórico: a busca espera 200 ms');
  await pagina.click('nav button[data-p=hist]');
  await pausa(100);
  const antes = (await corpos('historico_listar')).length;
  await pagina.locator('#hbusca').pressSequentially('motorista', {delay: 30});
  assert.equal((await corpos('historico_listar')).length, antes, 'buscou antes da espera');
  await gravou('historico_listar', {busca: 'motorista'}, antes + 1);
  await pagina.fill('#hbusca', '');
  await gravou('historico_listar', {busca: ''}, antes + 2);
  await pagina.waitForFunction(total => document.querySelectorAll('.hitem').length === total, DADOS.historico.length);

  passo('Histórico: corrigir, excluir e apagar tudo');
  const id = DADOS.historico.length;  // o mais novo abre sozinho
  await pagina.fill('#htexto', 'texto corrigido');
  await pagina.click('#hdet .principal');
  await gravou('historico_editar', {id, texto: 'texto corrigido'});
  await pagina.waitForSelector('#hsalvo.on');
  await pagina.click('#hexcluir');
  assert.equal((await corpos('historico_excluir')).length, 0, 'excluiu no 1º clique');
  await pausa(600);
  await pagina.click('#hexcluir');
  await gravou('historico_excluir', {id});
  await pagina.waitForFunction(() => document.activeElement.matches('.hitem[aria-current=true]'));
  await pagina.click('#hlimpar');
  assert.equal((await corpos('historico_apagar_tudo')).length, 0, 'apagou no 1º clique');
  await pausa(600);
  await pagina.click('#hlimpar');
  await gravou('historico_apagar_tudo', {});
  await pagina.waitForSelector('#hvazio:not([hidden])');
  assert.match(await texto('#hvazio'), /Nenhum ditado/);
  assert.ok(await pagina.locator('#hlimpar').isHidden(), '"Apagar tudo" com o histórico vazio');
});

const palavrasEEscrita = () => na({aba: 'voc'}, async ({pagina, corpos, gravou, selo}) => {
  passo('Palavras: o vocabulário espera 300 ms e vai inteiro');
  await pagina.fill('#novo', 'Tenaris');
  await pagina.press('#novo', 'Enter');
  assert.equal((await corpos('salvar_vocab')).length, 0, 'gravou antes da espera');
  await gravou('salvar_vocab', {termos: [...DADOS.vocab, 'Tenaris']});
  await selo('#vsalvo');
  passo('Palavras: comando falado e regra');
  await pagina.click('#cmds [data-chave=virgula]');
  await gravou('salvar_ajustes', {valores: {comandos: {virgula: false}}});
  await selo('#csalvo');
  await pagina.fill('#rq', 'meu pix');
  await pagina.fill('#re', 'um\\ndois');
  await pagina.press('#re', 'Enter');
  await gravou('substituicoes_salvar', {regras: [...DADOS.regras, {quando: 'meu pix', escreva: 'um\\ndois'}]});
  await selo('#rsalvo');

  passo('Escrita: modo padrão e por aplicativo');
  await pagina.click('nav button[data-p=esc]');
  await pagina.click('#esc-modos [data-v=formal]');
  await gravou('salvar_ajustes', {valores: {modo: 'formal'}}, 2);
  await selo('#esc-salvo');
  await pagina.fill('#esc-app', '  Teams ');
  await pagina.click('#esc-add');
  const modos = {...DADOS.ajustes.modos_apps, teams: 'literal'};
  await gravou('salvar_ajustes', {valores: {modos_apps: modos}}, 3);
  await selo('#esc-salvo-apps');
});

const desligarAtalhos = async () => {
  await na({aba: 'ata'}, async ({pagina, gravou, selo}) => {
    passo('Atalhos: desligar, religar com as teclas guardadas e ligar ao escolher outras');
    const linha = '.atalho[data-chave=atalho_colar]', ligado = () => pagina.isChecked(linha + ' .interruptor');
    assert.equal(await pagina.locator('.atalho[data-chave=atalho_ditar] .interruptor').count(), 0, 'ditar não desliga');
    await pagina.click(linha + ' .interruptor');
    await gravou('salvar_ajustes', {valores: {atalhos_desligados: ['atalho_colar']}});
    await selo(linha + ' .salvo');
    assert.equal(await pagina.textContent('#icolar'), '', 'o Início ainda anuncia o atalho desligado');
    await pagina.click(linha + ' .interruptor');
    await gravou('salvar_ajustes', {valores: {atalhos_desligados: [], atalho_colar: 'alt+win+v'}}, 2);
    await pagina.click(linha + ' .interruptor');
    await gravou('salvar_ajustes', {valores: {atalhos_desligados: ['atalho_colar']}}, 3);
    await pagina.click(linha + ' .alterar');
    await pagina.selectOption(linha + ' select', 'h');
    await gravou('salvar_ajustes', {valores: {atalho_colar: 'alt+win+h', atalhos_desligados: []}}, 4);
    assert.ok(await ligado(), 'escolher teclas não ligou o atalho');
  });
  const recusa = {ok: false, erro: 'Esse atalho se confunde com o de corrigir falando (alt+win+c).', conflito: 'atalho_corrigir'};
  await na({aba: 'ata'}, async ({pagina, gravou}) => {
    passo('Atalhos: conflito oferece desligar o outro e usar');
    const linha = '.atalho[data-chave=atalho_colar]';
    await pagina.click(linha + ' .alterar');
    await pagina.selectOption(linha + ' select', 'c');
    await pagina.click(linha + ' .msg button');
    await gravou('salvar_ajustes', {valores: {atalho_colar: 'alt+win+c', atalhos_desligados: ['atalho_corrigir']}}, 2);
  }, {salvar_ajustes: recusa});
  await na({aba: 'ata', ajustes: {...DADOS.ajustes, atalhos_desligados: ['atalho_colar']}}, async ({pagina, gravou}) => {
    passo('Atalhos: o aviso de conflito usa a lista de desligados de agora');
    const linha = '.atalho[data-chave=atalho_colar]';
    await pagina.evaluate(r => { window.__forcadas.salvar_ajustes = r; }, recusa);
    await pagina.click(linha + ' .interruptor');
    await pagina.waitForSelector(linha + ' .msg button');
    await pagina.evaluate(() => { delete window.__forcadas.salvar_ajustes; });
    await pagina.click('.atalho[data-chave=atalho_traduzir] .interruptor');
    await gravou('salvar_ajustes', {valores: {atalhos_desligados: ['atalho_colar', 'atalho_traduzir']}}, 2);
    await pagina.click(linha + ' .msg button');
    await gravou('salvar_ajustes', {valores: {atalho_colar: 'alt+win+v', atalhos_desligados: ['atalho_traduzir', 'atalho_corrigir']}}, 3);
    assert.equal(await pagina.evaluate(() => document.activeElement.className), 'btn leve alterar', 'o foco se perdeu');
  });
  await na({aba: 'ata'}, async ({pagina, gravou, texto}) => {
    passo('Atalhos: dois no caminho saem juntos, e o aviso fica na linha recusada');
    const linha = '.atalho[data-chave=atalho_traduzir]', botao = linha + ' .msg button';
    // cliques no mesmo instante: uma gravação só
    const clicar = (...alvos) => pagina.evaluate(l => l.forEach(a => document.querySelector(a).click()), alvos);
    await clicar(linha + ' .alterar', linha + ' .mod[data-m=alt]', linha + ' .mod[data-m=shift]');
    await pagina.waitForSelector(botao);
    assert.equal(await texto(botao), 'Desligar o de colar e o de corrigir e usar');
    await clicar(botao);
    await gravou('salvar_ajustes', {valores: {atalho_traduzir: 'alt+win', atalhos_desligados: ['atalho_colar', 'atalho_corrigir']}}, 2);
    await pagina.waitForSelector(botao);
    await clicar(botao, '.atalho[data-chave=atalho_corrigir] .interruptor');
    await pagina.waitForSelector(botao);
    assert.equal(await texto('.atalho[data-chave=atalho_corrigir] .msg'), '', 'aviso na linha errada');
  }, {salvar_ajustes: {ok: false, erro: 'Esse atalho se confunde com o de colar o último ditado (alt+win+v).',
    atalho: 'atalho_traduzir', conflito: 'atalho_colar'}});
  await na({aba: 'ata', ajustes: {...DADOS.ajustes, atalho_ditar: 'alt+win', atalho_colar: 'ctrl+alt+v', atalhos_desligados: ['atalho_corrigir']}},
    async ({pagina, gravou, texto}) => {
      passo('Atalhos: barrado pelo de ditar, oferece teclas livres');
      const linha = '.atalho[data-chave=atalho_corrigir]';
      await pagina.click(linha + ' .interruptor');
      await pagina.waitForSelector(linha + ' .msg button');
      assert.equal(await texto(linha + ' .msg button'), 'Usar Ctrl + Win + C');
      await pagina.click(linha + ' .msg button');
      await gravou('salvar_ajustes', {valores: {atalho_corrigir: 'ctrl+win+c', atalhos_desligados: []}}, 2);
    }, {salvar_ajustes: {ok: false, erro: 'Esse atalho se confunde com o de ditar (alt+win).', atalho: 'atalho_corrigir', conflito: 'atalho_ditar'}});
};

const atalhosESom = () => na({aba: 'ata'}, async ({pagina, corpos, gravou, selo}) => {
  passo('Atalhos: várias teclas viram uma gravação');
  const linha = '.atalho[data-chave=atalho_ditar]';
  await pagina.click(linha + ' .alterar');
  await pagina.click(linha + ' [data-m=alt]');
  await pagina.click(linha + ' [data-m=win]');
  await gravou('salvar_ajustes', {valores: {atalho_ditar: 'ctrl+alt'}});
  await selo(linha + ' .salvo');

  passo('Ajustes › Som: o volume espera 250 ms; baixar o modelo offline');
  await pagina.click('nav button[data-p=aju]');
  for (const v of ['70', '80']) {
    await pagina.$eval('#aju-vol', (e, v) => { e.value = v; e.dispatchEvent(new Event('change')); }, v);
  }
  assert.equal((await corpos('salvar_ajustes')).length, 1, 'gravou o volume antes da espera');
  await gravou('salvar_ajustes', {valores: {volume: 80}}, 2);
  await selo('#aju-salvo-som');
  await pagina.click('#aju-off-baixar');
  await gravou('offline_baixar', {});
});

const restoDosAjustes = () => na({aba: 'apar'}, async ({pagina, gravou, selo, texto}) => {
  passo('Ajustes › Aparência: tema na hora e luz');
  await pagina.click('#aju-tema [data-v=claro]');
  assert.equal(await pagina.getAttribute('html', 'data-theme'), 'claro');
  await gravou('salvar_ajustes', {valores: {tema: 'claro'}});
  await selo('#aju-salvo-apar');
  await pagina.click('#aju-cor [data-v=verde]');
  await gravou('salvar_ajustes', {valores: {luz: {...DADOS.ajustes.luz, cor: 'verde'}}}, 2);

  passo('Ajustes › Celular: novo código em 2 cliques e desligar');
  await pagina.click('#cel summary');
  await confirmar(pagina, '#cel-novo');
  await gravou('mic_nova_chave', {});
  await pagina.click('#cel-on');
  await gravou('salvar_ajustes', {valores: {microfone_pc: false}}, 3);
  await selo('#aju-salvo-cel');

  passo('Ajustes › Chave e Sobre');
  await pagina.fill('#aju-nova', 'gsk_de_teste_0000');
  await pagina.click('#aju-salvar');
  await gravou('salvar_chave', {chave: 'gsk_de_teste_0000'});
  await selo('#aju-salvo-key');
  await pagina.click('#aju-atualizar');
  await gravou('atualizar', {});
  assert.match(await texto('#aju-msg-atu'), /mais recente/);
  await pagina.click('[data-abrir=log]');
  await gravou('abrir', {alvo: 'log'});
  await pagina.keyboard.press('Escape');
  await gravou('fechar', {});
});

const recusado = () => na({aba: 'som'}, async ({pagina, corpos, gravou}) => {
  passo('gravação recusada: mostra o erro, relê e volta ao gravado');
  await pagina.selectOption('#aju-idioma', 'en');
  await gravou('salvar_ajustes', {valores: {idioma: 'en'}});
  assert.equal(await mensagem(pagina, '#aju-msg-idioma'), 'Recusado.');
  assert.equal(await pagina.inputValue('#aju-idioma'), 'pt');
  assert.equal((await corpos('ajustes')).length, 2, 'não releu os ajustes');
}, {salvar_ajustes: {ok: false, erro: 'Recusado.'}});

// ---------- o que protege de perder dado sem querer, e o que o erro faz com a tela ----------
const semSobrescrever = () => na({aba: 'esc'}, async ({pagina, corpos, gravou, texto}) => {
  passo('Escrita: aplicativo repetido não grava, avisa e leva ao seletor da linha');
  await pagina.fill('#esc-app', 'Outlook');
  await pagina.click('#esc-add');
  assert.equal(await texto('#esc-msg-apps'), '“outlook” já está na lista: troque o modo na linha dele.');
  assert.equal(await pagina.evaluate(() => document.activeElement.getAttribute('aria-label')), 'Modo de outlook');
  assert.equal((await corpos('salvar_ajustes')).length, 0, 'gravou por cima');
  await pagina.fill('#esc-app', 'winword');
  await pagina.click('#esc-add');
  await gravou('salvar_ajustes', {valores: {modos_apps: {...DADOS.ajustes.modos_apps, winword: 'literal'}}});
});

const escEmCampo = () => na({aba: 'hist'}, async ({pagina, corpos, gravou, texto}) => {
  passo('Esc na busca com texto limpa e relista; na busca vazia tira o foco');
  const fechou = async () => (await corpos('fechar')).length;
  const foco = () => pagina.evaluate(() => document.activeElement.tagName);
  await pagina.fill('#hbusca', 'motorista');
  await pagina.waitForFunction(total => document.querySelectorAll('.hitem').length < total, DADOS.historico.length);
  await pagina.press('#hbusca', 'Escape');
  assert.equal(await pagina.inputValue('#hbusca'), '');
  await pagina.waitForFunction(total => document.querySelectorAll('.hitem').length === total, DADOS.historico.length);
  await pagina.press('#hbusca', 'Escape');
  assert.equal(await foco(), 'BODY');
  passo('Esc no texto em edição, em outro campo e no seletor só tira o foco');
  await pagina.fill('#htexto', 'rascunho');
  await pagina.press('#htexto', 'Escape');
  assert.equal(await pagina.inputValue('#htexto'), 'rascunho');
  for (const [secao, campo] of [['pal', '#novo'], ['esc', '#esc-app-modo'], ['aju', '#aju-nova']]) {
    await pagina.click(`nav button[data-p=${secao}]`);
    await pagina.focus(campo);
    await pagina.keyboard.press('Escape');
    assert.equal(await foco(), 'BODY', campo);
  }
  assert.equal(await fechou(), 0, 'fechou com o foco em campo');
  passo('Esc com correção não salva não fecha e avisa');
  await pagina.keyboard.press('Escape');
  assert.match(await texto('#naofechou'), /correção não salva/);
  assert.equal(await fechou(), 0, 'fechou com rascunho');
  await pagina.click('nav button[data-p=hist]');
  await pagina.fill('#htexto', await pagina.evaluate(() => document.querySelector('#htexto').defaultValue || hItens.find(x => x.id === hSel).texto));
  await pagina.evaluate(() => document.activeElement.blur());
  passo('Esc fora de campo fecha, nas 6 seções');
  for (const [i, secao] of ['inicio', 'hist', 'pal', 'esc', 'ata', 'aju'].entries()) {
    await pagina.click(`nav button[data-p=${secao}]`);
    await pagina.evaluate(() => document.activeElement.blur());  // Palavras já abre com o foco no campo
    await pagina.keyboard.press('Escape');
    await gravou('fechar', {}, i + 1);
  }
});

const confirmacoes = () => na({aba: 'hist'}, async ({pagina, corpos, gravou}) => {
  passo('duplo clique não confirma, nem Enter segurado');
  const n = async comando => (await corpos(comando)).length;
  const armado = seletor => pagina.$eval(seletor, b => b.classList.contains('armado'));
  await pagina.dblclick('#hlimpar');
  assert.ok(await armado('#hlimpar'));
  await pausa(4200);
  await pagina.focus('#hlimpar');
  await pagina.keyboard.down('Enter');
  await pausa(600);
  await pagina.keyboard.down('Enter');
  await pagina.keyboard.up('Enter');
  assert.equal(await n('historico_apagar_tudo'), 0);
  await pagina.dblclick('#hexcluir');
  assert.equal(await n('historico_excluir'), 0);

  passo('"Excluir" armado não sai do lugar e desarma em 4 s, ao buscar, ao trocar de item e ao sair');
  const lugar = () => pagina.$eval('#hexcluir', b => JSON.stringify(b.getBoundingClientRect()));
  await pausa(4200);
  assert.ok(!await armado('#hexcluir'), 'não desarmou em 4 s');
  const antes = await lugar();
  await pagina.click('#hexcluir');
  assert.equal(await lugar(), antes);
  assert.equal(await pagina.textContent('#hexcluir'), 'Confirmar');
  await pagina.fill('#hbusca', 'a');
  assert.ok(!await armado('#hexcluir'), 'buscar não desarmou');
  await pausa(400);
  await pagina.click('#hexcluir');
  await pagina.click('.hitem:nth-of-type(2)');
  assert.ok(!await armado('#hexcluir'), 'trocar de item não desarmou');
  await pagina.click('#hexcluir');
  await pagina.click('nav button[data-p=inicio]');
  assert.ok(!await armado('#hexcluir'), 'sair da seção não desarmou');
  await pagina.click('nav button[data-p=hist]');
  assert.equal(await n('historico_excluir'), 0);
  await pausa(300);
  const id = await pagina.$eval('.hitem[aria-current=true]', b => Number(b.dataset.id));
  await confirmar(pagina, '#hexcluir');
  await gravou('historico_excluir', {id});
});

const apagarRecusado = () => na({aba: 'hist'}, async ({pagina}) => {
  passo('"Apagar tudo" recusado mostra o erro e a lista continua');
  await confirmar(pagina, '#hlimpar');
  assert.equal(await mensagem(pagina, '#herro'), 'Banco em uso.');
  assert.equal(await pagina.locator('.hitem').count(), DADOS.historico.length);
}, {historico_apagar_tudo: {ok: false, erro: 'Banco em uso.'}});

const ordemEMiniatura = () => na({aba: 'sub'}, async ({pagina, texto}) => {
  passo('Palavras: Vocabulário, Suas regras, Comandos falados; erro da regra acima do brilho');
  assert.deepEqual(await pagina.$$eval('#pal .gtopo h2', e => e.map(x => x.textContent)),
    ['Vocabulário', 'Suas regras', 'Comandos falados']);
  await pagina.fill('#rq', 'meu email');
  await pagina.fill('#re', 'x');
  await pagina.press('#re', 'Enter');
  assert.equal(await texto('#rmsg'), 'Já existe uma regra para “meu email”.');
  assert.ok(await pagina.$eval('#rmsg', e => e.getBoundingClientRect().bottom <= innerHeight - 25));

  passo('Aparência cabe sem rolar e a miniatura acompanha cor, espessura, posição e desligada');
  await pagina.click('nav button[data-p=aju]');
  await pagina.click('.aju-regua [data-g=apar]');
  const fundo = await pagina.$$eval('#apar .linha, #aju-tela',
    l => Math.max(...l.map(x => x.getBoundingClientRect().bottom)));
  assert.ok(fundo <= 580 - 25, 'a Aparência passa da janela: ' + fundo);
  const luz = () => pagina.$eval('#aju-previa', e => e.outerHTML);
  for (const botao of ['#aju-cor [data-v=roxo]', '#aju-esp [data-v=grossa]', '#aju-pos [data-v=topo]']) {
    const antes = await luz();
    await pagina.click(botao);
    assert.notEqual(await luz(), antes, botao);
  }
  await pagina.click('#aju-luz');
  assert.ok(await pagina.locator('#aju-previa').isHidden() && await pagina.locator('#aju-tela').isVisible());
});

const aparenciaLinux = () => na({aba: 'apar'}, async ({pagina, texto}) => {
  passo('Aparência no Linux fala da luz e a miniatura é a linha');
  const linhas = await texto('#apar');
  assert.ok(/Luz do ditado/.test(linhas) && /Espessura/.test(linhas) && /Grossa/.test(linhas), linhas);
  assert.ok(!/Barra do ditado|Tamanho|Grande/.test(linhas), linhas);
  const previa = () => pagina.$eval('#aju-previa', e => [e.childElementCount, e.offsetHeight, e.offsetWidth, e.style.background]);
  const [filhos, , largura, antes] = await previa();
  assert.ok(filhos === 0 && largura >= 86, 'a linha vai de ponta a ponta: ' + largura);
  await pagina.click('#aju-esp [data-v=grossa]');
  await pagina.click('#aju-cor [data-v=verde]');
  const [, altura, , depois] = await previa();
  assert.ok(altura === 4 && depois !== antes, altura + ' ' + depois);
}, {}, {agente: LINUX});

const celularCurto = () => na({aba: 'cel'}, async ({pagina, corpos}) => {
  passo('Celular: três passos; "Não conectou?" fechado, abre pelo teclado e não fecha a cada leitura');
  assert.equal(await pagina.locator('#cel-par li').count(), 3);
  assert.ok(await pagina.locator('#cel-novo').isHidden());
  const aberto = () => pagina.$eval('#cel details', d => d.open);
  await pagina.focus('#cel summary');
  await pagina.keyboard.press('Enter');
  assert.ok(await aberto(), 'Enter');
  await pagina.keyboard.press('Space');
  assert.ok(!await aberto(), 'Espaço');
  await pagina.keyboard.press('Space');
  const leituras = (await corpos('mic_estado')).length;
  await pausa(2300);
  assert.ok((await corpos('mic_estado')).length >= leituras + 2 && await aberto());
});

const botaoDesabilitado = () => na({aba: 'hist'}, async ({pagina}) => {
  passo('botão principal desabilitado não é azul; habilitado é');
  const fundo = s => pagina.$eval(s, b => [b.disabled, getComputedStyle(b).backgroundColor]);
  const azul = 'rgb(90, 162, 255)', tecla = 'rgb(31, 33, 38)';
  assert.deepEqual(await fundo('#hdet .principal'), [true, tecla]);
  await pagina.fill('#htexto', 'outro');
  assert.deepEqual(await fundo('#hdet .principal'), [false, azul]);
  await pagina.click('nav button[data-p=aju]');
  assert.deepEqual(await fundo('#aju-salvar'), [true, tecla]);
  await pagina.fill('#aju-nova', 'gsk_x');
  await pagina.mouse.move(0, 0);
  assert.deepEqual(await fundo('#aju-salvar'), [false, azul]);
});

const saidaSumida = () => na(
  {aba: 'cel', ajustes: {...DADOS.ajustes, microfone_ouvir: true, microfone_ouvir_saida: 'Caixa antiga'}},
  async ({pagina, corpos}) => {
    passo('"Tocar em" com a saída ausente não é refeito a cada leitura');
    await pagina.focus('#cel-saida');
    await pagina.evaluate(() => { window.__opcao = document.querySelector('#cel-saida').options[0]; });
    const leituras = (await corpos('mic_estado')).length;
    await pausa(3300);
    assert.ok((await corpos('mic_estado')).length >= leituras + 3);
    assert.ok(await pagina.evaluate(() => {
      const s = document.querySelector('#cel-saida');
      return s.options[0] === window.__opcao && document.activeElement === s && s.value === 'Caixa antiga';
    }));
  });

async function backendCaido() {
  await na({}, async ({pagina}) => {
    passo('comando rejeitado: Aceitar reabilita e avisa');
    await pagina.click('[aria-label="Aceitar Sprinter"]');
    assert.equal(await mensagem(pagina, '#imsg'), 'Não consegui salvar.');
    assert.ok(await pagina.isEnabled('[aria-label="Aceitar Sprinter"]'));
  }, {sugestao_resolver: 'rejeitar'});
  await na({aba: 'hist'}, async ({pagina}) => {
    passo('comando rejeitado: Salvar correção, Excluir e Apagar tudo avisam, sem perder o rascunho');
    await pagina.fill('#htexto', 'rascunho');
    await pagina.click('#hdet .principal');
    assert.equal(await mensagem(pagina, '#hmsg'), 'Não consegui salvar.');
    assert.ok(await pagina.isEnabled('#hdet .principal'));
    await confirmar(pagina, '#hexcluir');
    await pagina.waitForFunction(() => document.querySelector('#hmsg').textContent === 'Não consegui excluir.');
    assert.equal(await pagina.inputValue('#htexto'), 'rascunho');
    await confirmar(pagina, '#hlimpar');
    assert.equal(await mensagem(pagina, '#herro'), 'Não consegui apagar o histórico.');
  }, {historico_editar: 'rejeitar', historico_excluir: 'rejeitar', historico_apagar_tudo: 'rejeitar'});
  await na({aba: 'voc'}, async ({pagina}) => {
    passo('comando rejeitado: regra, modo, chave e "Ver log" avisam');
    await pagina.click('#regras .tirar');
    assert.equal(await mensagem(pagina, '#rmsg'), 'Não consegui salvar.');
    await pagina.click('nav button[data-p=esc]');
    await pagina.click('#esc-modos [data-v=formal]');
    assert.equal(await mensagem(pagina, '#esc-msg-modo'), 'Não consegui salvar.');
    await pagina.click('nav button[data-p=aju]');
    await pagina.fill('#aju-nova', 'gsk_de_teste_0000');
    await pagina.click('#aju-salvar');
    await pagina.waitForFunction(() => !document.querySelector('#aju-salvar').disabled);
    assert.equal(await pagina.textContent('#aju-msg-chave'), 'Não consegui validar agora.');
    await pagina.click('[data-abrir=log]');
    await pagina.waitForFunction(() => document.querySelector('#aju-msg-atu').textContent === 'Não consegui abrir.');
  }, {substituicoes_salvar: 'rejeitar', salvar_ajustes: 'rejeitar', salvar_chave: 'rejeitar', abrir: 'rejeitar'});

  const semGrupo = [
    ['mic_estado rejeita', {}, {mic_estado: 'rejeitar'}, '#cel-erro'],
    ['offline_estado rejeita', {}, {offline_estado: 'rejeitar'}, '#aju-off-msg'],
    ['som não monta', {dispositivos: null}, {}, '#aju-msg-som'],
    ['aparência não monta', {ajustes: {...DADOS.ajustes, luz: {cor: 'rosa'}}}, {}, '#aju-msg-apar'],
  ];
  for (const [caso, dados, respostas, erro] of semGrupo) {
    await na({...dados, aba: 'key'}, async ({pagina}) => {
      passo(`Ajustes fica de pé (${caso}): frase no grupo, Chave e Sobre funcionando`);
      assert.ok(await pagina.locator('nav button[data-p=aju]').isVisible());
      assert.match(await mensagem(pagina, erro), /^Não consegui/);
      await pagina.fill('#aju-nova', 'gsk_de_teste_0000');
      await pagina.click('#aju-salvar');
      await pagina.waitForFunction(() => document.querySelector('#aju-msg-chave').textContent.startsWith('Chave'));
      await pagina.click('#aju-atualizar');
      await pagina.waitForFunction(() => document.querySelector('#aju-msg-atu').textContent.includes('recente'));
    }, respostas);
  }
  await na({aba: 'cel'}, async ({pagina}) => {
    passo('Celular: a leitura que volta a funcionar limpa o erro');
    await pagina.evaluate(() => { window.__forcadas.mic_estado = 'rejeitar'; });
    await mensagem(pagina, '#cel-erro');
    assert.ok(await pagina.locator('#cel-card').isHidden());
    await pagina.evaluate(() => { delete window.__forcadas.mic_estado; });
    await pagina.waitForSelector('#cel-card', {state: 'visible'});
    assert.equal(await pagina.textContent('#cel-erro'), '');
  });
}

// ---------- carga lenta, gravação que falha, fechar com pendência, Troca e Copiar ----------
// Como `na`, para quem escolhe as opções de `abrir` e mexe na tela inteira.
async function comTela(opcoes, roteiro) {
  const tela = await abrir({tema: 'escuro', ...opcoes});
  try {
    await roteiro(tela);
    assert.deepEqual(tela.erros, [], 'erros de console');
  } finally {
    await tela.navegador.close();
  }
}
// Abre sem esperar a carga terminar, com alguns comandos segurados.
const carregando = (opcoes, roteiro) => comTela({esperar: false, ...opcoes}, tela => roteiro(tela.pagina));
const secaoAberta = pagina => pagina.evaluate(() => [
  document.querySelector('.pane.on')?.id, document.querySelector('nav [aria-current=page]')?.dataset.p,
]);
const carregou = async pagina => {
  await pagina.waitForFunction(() => window.__chamadas.some(c => c.comando === 'mostrar'));
  await pausa(100);
};

async function cargaLenta() {
  for (const comando of ['historico_listar', 'inicio']) {
    await carregando({atrasos: {[comando]: 2500}}, async pagina => {
      passo(`carga lenta (${comando}): a seção de chegada já está à vista`);
      await pausa(1600);
      assert.deepEqual(await secaoAberta(pagina), ['inicio', 'inicio']);
      assert.ok(await pagina.locator('#iestado').isVisible());
      assert.ok(!await pagina.evaluate(() => window.__chamadas.some(c => c.comando === 'mostrar')));
      await carregou(pagina);
      assert.deepEqual(await secaoAberta(pagina), ['inicio', 'inicio']);
    });
  }
  await carregando({atrasos: {historico_listar: 2500}}, async pagina => {
    passo('carga lenta: quem clica em outra seção fica nela');
    await pausa(800);
    await pagina.click('nav button[data-p=aju]');
    await carregou(pagina);
    assert.deepEqual(await secaoAberta(pagina), ['aju', 'aju']);
  });
  await carregando({atrasos: {historico_listar: 2500}, dados: {aba: 'som'}}, async pagina => {
    passo('carga lenta: quem já rolou a seção de chegada não volta ao topo');
    await pausa(800);
    await pagina.mouse.move(500, 300);
    await pagina.mouse.wheel(0, 600);
    await pausa(200);
    const rolado = await pagina.$eval('#aju', s => s.scrollTop);
    assert.ok(rolado > 300, 'a seção não rolou: ' + rolado);
    await carregou(pagina);
    assert.equal(await pagina.$eval('#aju', s => s.scrollTop), rolado);
  });
  await carregando({atrasos: {substituicoes_ler: 2500}, dados: {aba: 'sub'}}, async pagina => {
    passo('carga lenta em "sub": sem formulário antes da lista; no fim as regras estão à vista');
    await pausa(1000);
    assert.deepEqual(await secaoAberta(pagina), ['pal', 'pal']);
    assert.ok(await pagina.locator('#rq').isHidden(), 'adicionar agora gravaria por cima das regras');
    await carregou(pagina);
    assert.ok(await pagina.locator('#rq').isVisible());
    const topo = await pagina.$eval('#g-regras', g => g.getBoundingClientRect().top);
    assert.ok(topo > -2 && topo < 70, 'as regras não ficaram no alto: ' + topo);
  });
}

const gravarEReler = () => na({aba: 'esc'}, async ({pagina, texto}) => {
  passo('gravar e reler falham: o controle volta ao gravado');
  // uma gravação certa antes: o "gravado" de volta é o dela, não o da carga
  await pagina.click('#esc-modos [data-v=revisado]');
  await pagina.waitForSelector('#esc-salvo.on', {state: 'attached'});
  await pagina.click('nav button[data-p=pal]');
  await pagina.click('#cmds [data-chave=virgula]');
  await pagina.waitForSelector('#csalvo.on', {state: 'attached'});
  await pagina.evaluate(() => Object.assign(window.__forcadas, {salvar_ajustes: 'rejeitar', ajustes: 'rejeitar'}));
  const falhou = async (msg, ler, esperado) => {
    assert.equal(await mensagem(pagina, msg), 'Não consegui salvar.');
    assert.deepEqual(await ler(), esperado, msg);
  };
  await pagina.click('#cmds [data-chave=virgula]');
  await falhou('#cmsg', () => pagina.isChecked('#cmds [data-chave=virgula]'), false);
  await pagina.click('nav button[data-p=esc]');
  await pagina.click('#esc-modos [data-v=formal]');
  await falhou('#esc-msg-modo', () => pagina.getAttribute('#esc-modos [aria-checked=true]', 'data-v'), 'revisado');
  await pagina.selectOption('[aria-label="Modo de code"]', 'formal');
  await falhou('#esc-msg-apps', () => pagina.inputValue('[aria-label="Modo de code"]'), 'literal');
  await pagina.click('nav button[data-p=ata]');
  const linha = '.atalho[data-chave=atalho_ditar]';
  await pagina.click(linha + ' .alterar');
  await pagina.click(linha + ' [data-m=alt]');
  await falhou(linha + ' .msg', () => texto(linha + ' .teclas'), 'CtrlWin');
  await pagina.click('nav button[data-p=aju]');
  await pagina.selectOption('#aju-idioma', 'en');
  await falhou('#aju-msg-idioma', () => pagina.inputValue('#aju-idioma'), 'pt');
  await pagina.$eval('#aju-vol', e => { e.value = '90'; e.dispatchEvent(new Event('change')); });
  await falhou('#aju-msg-vol', () => pagina.inputValue('#aju-vol'), '60');
  await pagina.click('#aju-tema [data-v=claro]');
  await falhou('#aju-msg-apar', async () => [
    await pagina.getAttribute('#aju-tema [aria-pressed=true]', 'data-v'),
    await pagina.getAttribute('html', 'data-theme'),
  ], ['sistema', 'sistema']);
});

async function fecharComPendencia() {
  const vol = pagina => pagina.$eval('#aju-vol', e => { e.value = '80'; e.dispatchEvent(new Event('change')); });
  const ordem = async tela => (await tela.chamadas())
    .filter(c => /^(salvar_|fechar)/.test(c.comando)).map(c => c.comando);
  // Esc fora de campo, 50 ms depois de `agir`; devolve a tela para conferir o que saiu
  const escDepois = (opcoes, agir, conferir) => comTela(opcoes, async tela => {
    await agir(tela.pagina);
    await tela.pagina.evaluate(() => document.activeElement.blur());
    await pausa(50);
    assert.deepEqual(await ordem(tela), [], 'a gravação saiu antes do Esc: o passo não testou o fechamento');
    await tela.pagina.keyboard.press('Escape');
    await conferir(tela.pagina, () => ordem(tela));
  });
  passo('fechar logo depois de mudar: grava antes, e só fecha com a resposta');
  await escDepois({dados: {aba: 'som'}, atrasos: {salvar_ajustes: 500}}, vol, async (pagina, saiu) => {
    await pausa(200);
    assert.deepEqual(await saiu(), ['salvar_ajustes'], 'fechou sem esperar a resposta');
    await pagina.keyboard.press('Escape');
    await pausa(100);
    assert.deepEqual(await saiu(), ['salvar_ajustes'], 'o 2º Esc não esperou a resposta');
    await pausa(500);
    assert.deepEqual((await saiu()).slice(0, 2), ['salvar_ajustes', 'fechar']);
  });
  passo('fechar com volume e tema pendentes, e com um termo novo');
  await escDepois({dados: {aba: 'som'}}, async pagina => {
    await vol(pagina);
    await pagina.click('#aju-tema [data-v=claro]');
  }, async (pagina, saiu) => {
    await pausa(100);
    assert.deepEqual(await saiu(), ['salvar_ajustes', 'salvar_ajustes', 'fechar']);
  });
  await escDepois({dados: {aba: 'voc'}}, async pagina => {
    await pagina.fill('#novo', 'Tenaris');
    await pagina.press('#novo', 'Enter');
  }, async (pagina, saiu) => {
    await pausa(100);
    assert.deepEqual(await saiu(), ['salvar_vocab', 'fechar']);
  });
  passo('gravação que nunca responde: a janela fecha em 1 s');
  await escDepois({dados: {aba: 'som'}, atrasos: {salvar_ajustes: 1e8}}, vol, async (pagina, saiu) => {
    await pausa(700);
    assert.deepEqual(await saiu(), ['salvar_ajustes']);
    await pausa(600);
    assert.deepEqual(await saiu(), ['salvar_ajustes', 'fechar']);
  });
  passo('o fechar de "atualizado" também grava o que esperava');
  await na({aba: 'som'}, async ({pagina, corpos}) => {
    await pagina.click('#aju-atualizar');
    await pausa(1400);
    await vol(pagina);
    await pausa(400);
    const saiu = await pagina.evaluate(() => window.__chamadas.map(c => c.comando)
      .filter(c => c === 'salvar_ajustes' || c === 'fechar'));
    assert.deepEqual(saiu, ['salvar_ajustes', 'fechar']);
    assert.deepEqual((await corpos('salvar_ajustes'))[0], {valores: {volume: 80}});
  }, {atualizar: {situacao: 'atualizado', detalhe: '1.0.1'}});
}

async function trocaRecusada() {
  const corrigir = async pagina => {
    await pagina.fill('#htexto', 'Reunião com a Tenaris às dez, levar o orçamento da van executiva.');
    await pagina.click('#hdet .principal');
    await pagina.click('text=Adicionar ao vocabulário');
  };
  const naLista = pagina => pagina.$$eval('.chip span', e => e.some(x => x.textContent === 'Tenaris'));
  for (const resposta of [{ok: false}, 'rejeitar']) {
    await na({aba: 'hist'}, async ({pagina, gravou, texto}) => {
      passo(`"Troca" com o vocabulário ${resposta === 'rejeitar' ? 'caído' : 'recusando'}: erro e tentar de novo`);
      await corrigir(pagina);
      await pagina.waitForFunction(() => document.querySelector('#hmsg').textContent.includes('vocabulário'));
      assert.equal(await texto('#hmsg'), 'Não consegui salvar o vocabulário.');
      assert.doesNotMatch(await texto('.troca p'), /adicionado|já está/);
      assert.ok(!await naLista(pagina), 'o termo ficou em Palavras');
      await pagina.evaluate(() => { delete window.__forcadas.salvar_vocab; });
      await pagina.click('text=Adicionar ao vocabulário');
      await gravou('salvar_vocab', {termos: [...DADOS.vocab, 'Tenaris']}, 2);
      await pagina.waitForFunction(() => document.querySelector('.troca p').textContent.includes('adicionado'));
      assert.ok(await naLista(pagina));
    }, {salvar_vocab: resposta});
  }
}

const copiar = () => na({}, async ({pagina, texto}) => {
  passo('Copiar: só diz "Copiado." quando copiou; o 2º clique reinicia o tempo');
  const lugares = [['inicio', '#icopiar', '#icopiado'], ['hist', '#hcopiar', '#hmsg']];
  const area = copia => pagina.evaluate(copia => {
    Object.defineProperty(navigator, 'clipboard', {configurable: true, value: {
      writeText: () => (copia ? Promise.resolve() : Promise.reject(new Error('negado'))),
    }});
    document.execCommand = () => copia;
  }, copia);
  for (const [secao, botao, msg] of lugares) {
    await pagina.click(`nav button[data-p=${secao}]`);
    await area(false);
    await pagina.click(botao);
    assert.equal(await mensagem(pagina, msg), 'Não consegui copiar.');
    await area(true);
    await pagina.click(botao);
    await pagina.waitForFunction(s => document.querySelector(s).textContent === 'Copiado.', msg);
    await pausa(1500);
    await pagina.click(botao);
    await pausa(1500);  // 3 s depois do 1º clique, 1,5 s depois do 2º
    assert.equal(await texto(msg), 'Copiado.', 'o temporizador do 1º clique apagou o aviso do 2º');
    await pagina.waitForFunction(s => !document.querySelector(s).textContent, msg, {timeout: 2000});
  }
});

// nome antigo de aba → [seção, grupo que tem de aparecer no alto]
const NOMES = {
  inicio: ['inicio'], hist: ['hist'], voc: ['pal'], sub: ['pal', 'g-regras'], esc: ['esc'],
  som: ['aju', 'som'], apar: ['aju', 'apar'], cel: ['aju', 'cel'], key: ['aju', 'key'], sob: ['aju', 'sob'],
};
async function nomesAntigos() {
  for (const [nome, [secao, grupo]] of Object.entries(NOMES)) {
    passo(`nome antigo "${nome}" → ${secao}${grupo ? ' › ' + grupo : ''}`);
    await na({aba: nome}, async ({pagina}) => {
      assert.equal(await pagina.getAttribute('.pane.on', 'id'), secao);
      if (!grupo) return;
      const noAlto = await pagina.evaluate(g => {
        const area = document.querySelector('.pane.on'), caixa = area.getBoundingClientRect();
        const topo = document.getElementById(g).getBoundingClientRect().top - caixa.top;
        // no alto, ou a área já rolou até o fim e o grupo está à vista
        const noFim = area.scrollTop >= area.scrollHeight - area.clientHeight - 1;
        return (topo > -2 && topo < 70) || (noFim && topo > 0 && topo < caixa.height);
      }, grupo);
      assert.ok(noAlto, `o grupo ${grupo} não ficou no alto`);
      if (nome === 'key') assert.equal(await pagina.evaluate(() => document.activeElement.id), 'aju-nova');
    });
  }
}

async function modoAntigo() {
  passo('modo antigo: só Palavras e Ajustes, por api/…');
  const tela = await abrirAntigo();
  const {pagina} = tela;
  const corpo = async rota => (await tela.chamadas()).find(c => c.rota === rota)?.corpo;
  const visiveis = seletor => pagina.$$eval(seletor, e => e.map(x => x.dataset.p || x.id));
  try {
    assert.deepEqual(await visiveis('nav button:not([hidden])'), ['pal', 'aju']);
    assert.ok(await pagina.locator('#g-cmd').isHidden() && await pagina.locator('#g-regras').isHidden());
    await pagina.fill('#novo', 'Tenaris');
    await pagina.press('#novo', 'Enter');
    await pagina.click('nav button[data-p=aju]');
    assert.deepEqual(await visiveis('#aju > div:not(.aju-regua):not([hidden])'), ['key', 'sob']);
    await pagina.fill('#aju-nova', 'gsk_de_teste_0000');
    await pagina.click('#aju-salvar');
    await pagina.click('#aju-atualizar');
    await pagina.click('[data-abrir=log]');
    await pausa(2200);
    await pagina.evaluate(() => window.dispatchEvent(new Event('pagehide')));
    await pausa(200);
    assert.deepEqual(await corpo('vocab'), {termos: ['Betinhos', 'Tenaris']});
    assert.deepEqual(await corpo('chave'), {chave: 'gsk_de_teste_0000'});
    assert.deepEqual(await corpo('atualizar'), {});
    assert.deepEqual(await corpo('abrir'), {alvo: 'log'});
    const rotas = (await tela.chamadas()).map(c => c.rota);
    assert.ok(rotas.includes('ping') && rotas.includes('fim'), 'faltou api/ping ou api/fim');
    assert.deepEqual(tela.erros, []);
  } finally {
    await tela.navegador.close();
  }
  passo('modo antigo com o servidor em erro: a casca diz o que houve');
  const quebrada = await abrirAntigo({respostas: {estado: {erro: 'sem token'}}});
  try {
    assert.match(await quebrada.pagina.textContent('.pane.on'), /Não consegui falar/);
    assert.equal(await quebrada.pagina.locator('#novo').count(), 0, 'sobrou campo que gravaria por cima');
    await quebrada.pagina.click('nav button[data-p=aju]');
    assert.match(await quebrada.pagina.textContent('.pane.on'), /Não consegui falar/);
    assert.deepEqual(quebrada.erros, []);
  } finally {
    await quebrada.navegador.close();
  }
}

async function cobertura() {
  passo('os 19 comandos da janela foram chamados');
  const tela = await abrir();
  let comandos;
  try {
    comandos = await tela.pagina.evaluate(() => Object.values(COMANDOS));
  } finally {
    await tela.navegador.close();
  }
  assert.equal(comandos.length, 19);
  assert.deepEqual(comandos.filter(c => !chamados.has(c)), [], 'comando sem prova');
}

module.exports = async () => {
  const falhas = [];
  const rodar = parte => parteAtual.run({passo: parte.name}, () => parte().catch(e => {
    falhas.push(`FALHOU em "${parteAtual.getStore().passo}": ${e.message}`);
  }));
  const partes = [
    inicioEHistorico, palavrasEEscrita, atalhosESom, desligarAtalhos, restoDosAjustes, recusado, semSobrescrever, escEmCampo,
    confirmacoes, apagarRecusado, ordemEMiniatura, aparenciaLinux, celularCurto, botaoDesabilitado, saidaSumida, backendCaido,
    cargaLenta, gravarEReler, fecharComPendencia, trocaRecusada, copiar, nomesAntigos, modoAntigo,
  ];
  // três de cada vez, cada uma no seu navegador; a cobertura vem depois porque soma os comandos de todas
  await Promise.all([0, 1, 2].map(async () => { while (partes.length) await rodar(partes.shift()); }));
  if (!falhas.length) await rodar(cobertura);
  if (falhas.length) throw new Error(falhas.join('\n'));
  console.log('roteiro: tudo passou');
};

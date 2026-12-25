// `bancada.cjs roteiro`: uma ação por tipo de gravação, conferindo comando e corpo (Tauri simulado).
// Não repete as validações do Rust nem olha pixel: prova o que a tela manda e o que faz com a resposta.
'use strict';
const assert = require('assert/strict');
const {abrir, abrirAntigo, DADOS} = require('./bancada.cjs');

const pausa = ms => new Promise(r => setTimeout(r, ms));
const chamados = new Set();
let passoAtual = '';
const passo = nome => { passoAtual = nome; console.log('· ' + nome); };

// Abre a tela, roda o roteiro e exige console limpo no fim.
async function na(dados, roteiro, respostas = {}) {
  const tela = await abrir({tema: 'escuro', dados, respostas});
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
  } finally {
    (await tela.chamadas()).forEach(c => chamados.add(c.comando));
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
  await pagina.click('#hexcluir');
  await gravou('historico_excluir', {id});
  await pagina.waitForFunction(() => document.activeElement.matches('.hitem[aria-current=true]'));
  await pagina.click('#hlimpar');
  assert.equal((await corpos('historico_apagar_tudo')).length, 0, 'apagou no 1º clique');
  await pagina.click('#hlimpar');
  await gravou('historico_apagar_tudo', {});
  await pagina.waitForSelector('#hvazio:not([hidden])');
  assert.match(await texto('#hvazio'), /Nenhum ditado/);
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
  await pagina.click('#cel-novo');
  await pagina.click('#cel-novo');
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

const recusado = () => na({aba: 'som'}, async ({pagina, corpos, gravou, texto}) => {
  passo('gravação recusada: mostra o erro, relê e volta ao gravado');
  await pagina.selectOption('#aju-idioma', 'en');
  await gravou('salvar_ajustes', {valores: {idioma: 'en'}});
  await pagina.waitForFunction(() => document.querySelector('#aju-msg-idioma').textContent);
  assert.equal(await texto('#aju-msg-idioma'), 'Recusado.');
  assert.equal(await pagina.inputValue('#aju-idioma'), 'pt');
  assert.equal((await corpos('ajustes')).length, 2, 'não releu os ajustes');
}, {salvar_ajustes: {ok: false, erro: 'Recusado.'}});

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
  const comandos = await tela.pagina.evaluate(() => Object.values(COMANDOS));
  await tela.navegador.close();
  assert.equal(comandos.length, 19);
  assert.deepEqual(comandos.filter(c => !chamados.has(c)), [], 'comando sem prova');
}

module.exports = async () => {
  try {
    for (const parte of [
      inicioEHistorico, palavrasEEscrita, atalhosESom, restoDosAjustes, recusado, nomesAntigos, modoAntigo,
      cobertura,
    ]) await parte();
  } catch (e) {
    throw new Error(`FALHOU em "${passoAtual}": ${e.message}`);
  }
  console.log('roteiro: tudo passou');
};

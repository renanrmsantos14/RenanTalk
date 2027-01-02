//! Medidas e contas da barra, sem nada de tela. Desenho aprovado em docs/features/barra-ditado/prototipo.html:
//! faixa de áudio de poucas barras grossas, que se acende no envio e se junta no selo do ✓, fonte Manrope. Medidas em px a 96 dpi.

pub const ALTURA: f64 = 46.0;
pub const LARGURA: f64 = 320.0;
pub const LARGURA_MAX: f64 = 470.0; // mensagem de erro comprida; acima disso o texto ganha reticências
pub const LARGURA_PROC: f64 = 230.0;
pub const LARGURA_COLADO: f64 = 136.0;
pub const MARGEM: f64 = 19.0; // do nome do microfone e do tempo até a ponta da barra
pub const FITA_ESQ: f64 = 84.0; // da borda esquerda até as barras da voz
pub const COM_BANDEIRA: f64 = 31.0; // a bandeira do inglês e o respiro dela empurram o resto
const PASSO: f64 = 8.0; // de uma barra à outra
const BARRA: f64 = 5.0; // largura; no silêncio a barra é uma bolinha desse tamanho
const ALTA: f64 = 32.0; // barra com o volume no máximo
pub const SELO: f64 = 11.0; // raio do selo verde
pub const SELO_TEXTO: f64 = 2.0 * SELO + 8.0; // da esquerda do selo até "Colado"
pub const CERTO_TRACO: f64 = 2.6; // grossura do ✓
const PONTO: f64 = 6.0; // as barras se juntam num ponto desse tamanho
const JUNTA_S: f64 = 0.22;
const NASCE_S: f64 = 0.16; // o selo nasce um pouco antes de as barras chegarem
const POR_SEGUNDO: f64 = 10.0; // barras novas por segundo
const QUANTAS: usize = 24; // barras que mostram a gravação no envio e que se juntam no selo
const ACENDE_S: f64 = 1.25; // a luz percorre a gravação nesse tempo
const VOLTA_S: f64 = 1.5; // e recomeça depois de uma pausa
const VAI_S: f64 = 0.42; // da barra até o ícone na bandeja
const VOLTA_DO_VOO_S: f64 = 0.22; // um aviso novo no meio do caminho traz a barra de volta
const BOLINHA: f64 = 11.0; // a bolinha de "ao vivo" do ícone
pub const LETRA_S: f64 = 0.34;
pub const ENTRE_LETRAS_S: f64 = 0.016;
const DIGITO_S: f64 = 0.42;

/// As cores da barra, chapadas. O bloco acompanha o tema do Windows.
#[derive(Clone, Copy)]
pub struct Tema {
    pub fundo: u32,
    pub fio: u32,
    pub texto: u32,
    pub apagado: u32,
    pub por_vir: u32, // barras que a luz do envio ainda não alcançou
    pub certo: u32,
    pub aviso: u32,
    pub erro: u32,
    pub sobre: u32, // texto em cima da cor da voz
    pub neutro: u32, // botão que não é a ação principal
    pub voz: u32,   // as barras e o botão, na cor escolhida nos ajustes
}

pub fn tema(cor: &str, claro: bool) -> Tema {
    let (no_escuro, no_claro) = cores(cor);
    if claro {
        return Tema {
            fundo: 0xFFFFFF,
            fio: 0xC9CDD4,
            texto: 0x111317,
            apagado: 0x5C626C,
            por_vir: 0xC3C8D0,
            certo: 0x137A39,
            aviso: 0x8A5C00,
            erro: 0xB42318,
            sobre: 0xFFFFFF,
            neutro: 0xECEEF1,
            voz: no_claro,
        };
    }
    Tema {
        fundo: 0x0E1013,
        fio: 0x2B2E35,
        texto: 0xF2F3F5,
        apagado: 0x8D929B,
        por_vir: 0x3A404B,
        certo: 0x4ADE80,
        aviso: 0xF5B94A,
        erro: 0xFF5A66,
        sobre: 0x05101F,
        neutro: 0x1F2126,
        voz: no_escuro,
    }
}

/// A cor da voz no tema escuro e no claro.
fn cores(nome: &str) -> (u32, u32) {
    match nome {
        "verde" => (0x4ADE80, 0x137A39),
        "roxo" => (0xA78BFA, 0x6D43D9),
        "ambar" => (0xF5B94A, 0xA86800),
        _ => (0x5AA2FF, 0x1D64D8),
    }
}

/// O ajuste "espessura" da luz antiga é o tamanho da barra.
pub fn tamanho(nome: &str) -> f64 {
    match nome {
        "fina" => 0.85,
        "grossa" => 1.25,
        _ => 1.0,
    }
}

/// Desaceleração da barra: perto de cubic-bezier(.23, 1, .32, 1).
pub fn curva(p: f64) -> f64 {
    1.0 - (1.0 - p.clamp(0.0, 1.0)).powi(4)
}

fn suave(p: f64) -> f64 {
    let p = p.clamp(0.0, 1.0);
    p * p * (3.0 - 2.0 * p)
}

pub fn entre(a: f64, b: f64, p: f64) -> f64 {
    a + (b - a) * p
}

/// Cor entre `a` (p = 0) e `b` (p = 1).
pub fn mistura(a: u32, b: u32, p: f64) -> u32 {
    [0, 8, 16].iter().map(|d| (entre((a >> d & 255) as f64, (b >> d & 255) as f64, p).round() as u32) << d).sum()
}

/// Um quadro da mola da largura (passa um pouco do ponto e volta); quadro atrasado não faz a barra saltar.
pub fn mola(mut valor: f64, mut veloc: f64, alvo: f64, dt: f64) -> (f64, f64) {
    let dt = dt.clamp(0.0, 0.05) / 8.0;
    for _ in 0..8 {
        veloc += ((alvo - valor) * 260.0 - veloc * 23.0) * dt;
        valor += veloc * dt;
    }
    (valor, veloc)
}

/// O selo redondo do ✓ de "Colado" num instante.
pub struct Selo {
    pub raio: f64,
    pub abre: f64, // de 0 (selo no meio da barra) a 1 (selo no lugar, com o texto ao lado)
    risco: f64,    // quanto do ✓ já foi riscado, de 0 a 1
}

/// `t` conta do fim do envio. O selo nasce do ponto em que as barras se juntaram, passa um pouco do tamanho e volta.
pub fn selo(t: f64, parado: bool) -> Selo {
    if parado {
        return Selo { raio: SELO, abre: 1.0, risco: 1.0 };
    }
    let n = t - NASCE_S;
    let raio = if n < 0.0 { 0.0 } else { entre(PONTO / 2.0, SELO, 1.0 - (-15.0 * n).exp() * (17.0 * n).cos()) };
    Selo { raio, abre: curva((t - 0.3) / 0.32), risco: suave((t - 0.26) / 0.2) }
}

impl Selo {
    /// Os pontos do ✓ já riscado, em volta do centro do selo.
    pub fn certo(&self) -> Vec<(f64, f64)> {
        const PONTAS: [(f64, f64); 3] = [(-5.0, 0.0), (-1.4, 3.6), (5.0, -3.6)];
        const DESCE: f64 = 0.35; // parte do risco que é o traço curto
        let meio = |a: (f64, f64), b: (f64, f64), p: f64| (entre(a.0, b.0, p), entre(a.1, b.1, p));
        if self.risco <= 0.0 {
            return vec![];
        }
        let mut pontos = vec![PONTAS[0], meio(PONTAS[0], PONTAS[1], (self.risco / DESCE).min(1.0))];
        if self.risco > DESCE {
            pontos.push(meio(PONTAS[1], PONTAS[2], (self.risco - DESCE) / (1.0 - DESCE)));
        }
        pontos
    }
}

/// A barra a caminho do ícone: o conteúdo apaga, a cápsula fecha em círculo e o círculo encolhe até a bolinha verde.
pub struct Voo {
    pub anda: f64, // de 0 (no lugar) a 1 (no ícone)
    pub escala: f64,
    pub larga: f64,
    pub conteudo: f64, // opacidade do texto e dos botões
    pub verde: f64,
    pub alfa: f64,
}

pub fn voo(p: f64, larga: f64) -> Voo {
    let p = p.clamp(0.0, 1.0);
    let anda = suave(p.powf(0.73)); // perto de cubic-bezier(.5, 0, .2, 1)
    Voo {
        anda,
        escala: entre(1.0, BOLINHA / ALTURA, anda),
        larga: entre(larga, ALTURA.min(larga), suave(p / 0.6)),
        conteudo: 1.0 - (p / 0.3).min(1.0),
        verde: suave((p - 0.35) / 0.4),
        alfa: 1.0 - ((p - 0.85) / 0.15).max(0.0),
    }
}

/// O quanto do caminho já foi feito, um quadro depois. Interrompido, volta de onde estava.
pub fn voar(p: f64, indo: bool, dt: f64) -> f64 {
    let dt = dt.clamp(0.0, 0.05);
    (if indo { p + dt / VAI_S } else { p - dt / VOLTA_DO_VOO_S }).clamp(0.0, 1.0)
}

/// Volume (1 é voz normal, 2,3 é alta) em altura de barra, de 0 a 1. A curva deixa folga acima da voz
/// normal, para as sílabas aparecerem, e ainda mexe as barras com microfone baixo.
pub fn nivel(volume: f64) -> f64 {
    (volume / 2.3).clamp(0.0, 1.0).powf(0.4)
}

fn tempo(segundos: f64) -> String {
    let s = segundos.max(0.0) as u64;
    format!("{}:{:02}", s / 60, s % 60)
}

pub struct Traco {
    pub x: f64,
    pub y: f64, // do centro da barra
    pub largo: f64,
    pub altura: f64,
    pub cor: u32,
}

/// Altura da barra para um volume de 0 a 1.
fn altura(v: f64) -> f64 {
    (ALTA * v).max(BARRA)
}

/// As barras da voz: uma a cada 1/10 s, com o maior volume desse pedaço.
#[derive(Default)]
pub struct Gravacao {
    barras: Vec<f64>,
    pico: f64,
}

impl Gravacao {
    pub fn ouvir(&mut self, v: f64) {
        self.pico = self.pico.max(v);
    }

    pub fn avancar(&mut self, t: f64) {
        let devidas = (t.max(0.0) * POR_SEGUNDO) as usize;
        if devidas > self.barras.len() {
            self.barras.resize(devidas, self.pico); // quadro atrasado: repete em vez de abrir um buraco
            self.pico = 0.0;
        }
    }

    /// A gravação inteira em QUANTAS barras: (índice, posição de 0 a 1, volume médio do trecho).
    /// Sem gravação (reanálise de um áudio guardado), barras iguais.
    fn inteira(&self) -> impl Iterator<Item = (f64, f64, f64)> + '_ {
        (0..QUANTAS).map(|i| {
            let (de, ate) = (i * self.barras.len() / QUANTAS, (i + 1) * self.barras.len() / QUANTAS);
            let trecho = self.barras.get(de..ate.max(de + 1));
            let v = trecho.map_or(0.3, |t| t.iter().sum::<f64>() / t.len() as f64);
            (i as f64, i as f64 / (QUANTAS - 1) as f64, v)
        })
    }

    /// Gravando: a faixa anda da direita para a esquerda, uma barra inteira por vez (não treme).
    pub fn correndo(&self, esq: f64, dir: f64, cor: u32) -> Vec<Traco> {
        let cabem = ((dir - esq) / PASSO).max(0.0) as usize;
        let volumes = self.barras.iter().rev().copied().chain(std::iter::repeat(0.0));
        volumes
            .take(cabem)
            .enumerate()
            .map(|(i, v)| Traco { x: dir - BARRA / 2.0 - i as f64 * PASSO, y: 0.0, largo: BARRA, altura: altura(v), cor })
            .collect()
    }

    /// A gravação inteira fica parada e se acende da esquerda para a direita.
    pub fn escrevendo(&self, t: f64, centro: f64, tema: &Tema, parado: bool) -> Vec<Traco> {
        let luz = if parado { 0.5 } else { suave(t % VOLTA_S / ACENDE_S) } * QUANTAS as f64;
        self.inteira()
            .map(|(i, u, v)| {
                let cresce = if parado { 1.0 } else { curva((t - u * 0.12) / 0.3) };
                Traco {
                    x: no_meio(i, centro),
                    y: 0.0,
                    largo: BARRA,
                    altura: entre(BARRA, altura(v), cresce),
                    cor: mistura(tema.por_vir, tema.voz, (luz - i).clamp(0.0, 1.0)),
                }
            })
            .collect()
    }

    /// As barras correm para o meio e viram um ponto, de onde nasce o selo. Vazio depois que chegaram.
    pub fn juntando(&self, t: f64, centro: f64, tema: &Tema, parado: bool) -> Vec<Traco> {
        let p = suave(t / JUNTA_S);
        if parado || p >= 1.0 {
            return vec![];
        }
        self.inteira()
            .map(|(i, _, v)| Traco {
                x: entre(no_meio(i, centro), centro, p),
                y: 0.0,
                largo: entre(BARRA, PONTO, p),
                altura: entre(altura(v), PONTO, p),
                cor: tema.voz,
            })
            .collect()
    }
}

/// Onde fica a barra `i` da gravação inteira, em volta do centro.
fn no_meio(i: f64, centro: f64) -> f64 {
    centro + (i - (QUANTAS - 1) as f64 / 2.0) * PASSO
}

pub struct Digito {
    pub novo: char,
    pub antes: char,
    mudou: f64,
}

impl Digito {
    /// Progresso da troca, de 0 a 1.
    pub fn troca(&self, agora: f64) -> f64 {
        curva((agora - self.mudou) / DIGITO_S)
    }
}

/// O tempo: o dígito novo sobe para o lugar e o antigo sai por cima.
#[derive(Default)]
pub struct Relogio {
    pub digitos: Vec<Digito>,
}

impl Relogio {
    pub fn acertar(&mut self, segundos: f64, agora: f64) {
        let novo = tempo(segundos);
        if novo.len() != self.digitos.len() {
            self.digitos = novo.chars().map(|c| Digito { novo: c, antes: c, mudou: f64::NEG_INFINITY }).collect();
            return;
        }
        for (d, c) in self.digitos.iter_mut().zip(novo.chars()) {
            if d.novo != c {
                *d = Digito { novo: c, antes: d.novo, mudou: agora };
            }
        }
    }
}

#[cfg(test)]
mod testes {
    use super::*;

    #[test]
    fn mola_chega_no_alvo_passa_um_pouco_e_aguenta_quadro_atrasado() {
        let (mut v, mut vel, mut maior) = (320.0, 0.0, 0.0f64);
        for _ in 0..90 {
            (v, vel) = mola(v, vel, 400.0, 1.0 / 60.0);
            maior = maior.max(v);
        }
        assert!((v - 400.0).abs() < 0.5, "{v}");
        assert!(maior > 400.0 && maior < 410.0, "{maior}");
        for dt in [-3.0, 0.0, 9.0] {
            let (v, _) = mola(320.0, 0.0, 400.0, dt);
            assert!((320.0..410.0).contains(&v), "{dt}: {v}");
        }
    }

    #[test]
    fn voz_sobe_a_barra_e_silencio_nao() {
        assert_eq!(nivel(0.0), 0.0);
        assert!(ALTA * nivel(0.008) < BARRA && ALTA * nivel(0.05) > BARRA, "chiado é bolinha, voz baixa não");
        assert!((0.6..0.8).contains(&nivel(1.0)), "voz normal deixa folga");
        assert_eq!((nivel(2.3), nivel(9.0)), (1.0, 1.0));
    }

    #[test]
    fn faixa_cabe_na_area_e_a_voz_entra_pela_direita() {
        let mut g = Gravacao::default();
        assert!(g.correndo(84.0, 260.0, 1).iter().all(|b| b.altura == BARRA), "silêncio é uma linha de bolinhas");
        for q in 0..600 {
            g.ouvir(0.5);
            g.avancar(q as f64 / 60.0);
            let faixa = g.correndo(84.0, 260.0, 1);
            assert_eq!(faixa.len(), 22);
            assert!(faixa.iter().all(|b| b.x - BARRA / 2.0 >= 84.0 && b.x + BARRA / 2.0 <= 260.0));
        }
        assert_eq!(g.barras.len(), 99);
        g.ouvir(1.0);
        g.avancar(10.0);
        let faixa = g.correndo(84.0, 260.0, 1);
        assert_eq!((faixa[0].altura, faixa[1].altura), (ALTA, ALTA / 2.0));
        assert!(g.correndo(84.0, 60.0, 1).is_empty(), "barra ainda estreita");
    }

    #[test]
    fn a_gravacao_se_acende_e_se_junta_no_meio() {
        let tema = tema("roxo", false);
        for gravou in [0.0, 1.0, 20.0] {
            let mut g = Gravacao::default();
            g.ouvir(0.8);
            g.avancar(gravou);
            let acesas = |t| g.escrevendo(t, 115.0, &tema, false).iter().filter(|b| b.cor == tema.voz).count();
            assert_eq!((acesas(0.0), acesas(ACENDE_S)), (0, QUANTAS));
            assert!((1..QUANTAS).contains(&acesas(ACENDE_S / 2.0)));
            let quase = g.juntando(JUNTA_S * 0.95, 68.0, &tema, false);
            assert_eq!(quase.len(), QUANTAS);
            assert!(quase.iter().all(|b| (b.x - 68.0).abs() < 2.0 && b.altura < PONTO + 1.0), "viram um ponto no meio");
            assert!(g.juntando(JUNTA_S, 68.0, &tema, false).is_empty());
        }
    }

    #[test]
    fn selo_nasce_passa_um_pouco_do_tamanho_e_risca_o_certo() {
        assert_eq!(selo(NASCE_S - 0.01, false).raio, 0.0);
        assert!(selo(NASCE_S, false).raio > 0.0 && NASCE_S < JUNTA_S, "sem quadro vazio entre as barras e o selo");
        let maior = (0..120).map(|q| selo(q as f64 / 120.0, false).raio).fold(0.0, f64::max);
        assert!(maior > SELO && maior < SELO + 1.0, "{maior}");
        for s in [selo(1.0, false), selo(0.0, true)] {
            assert!((s.raio - SELO).abs() < 0.01 && s.abre == 1.0);
            assert_eq!(s.certo().last(), Some(&(5.0, -3.6)));
        }
        assert!(selo(0.2, false).certo().is_empty());
    }

    #[test]
    fn gravacao_longa_mostra_a_media_de_cada_trecho() {
        // fala e pausa alternadas: pegar uma barra a cada quatro cairia sempre na pausa
        let g = Gravacao { barras: [0.0, 0.8, 0.0, 0.8].repeat(QUANTAS), ..Default::default() };
        assert!(g.inteira().all(|(_, _, v)| (v - 0.4).abs() < 1e-9));
    }

    /// Contraste WCAG entre duas cores.
    fn contraste(a: u32, b: u32) -> f64 {
        let luz = |cor: u32| {
            let canal = |d: u32| {
                let c = (cor >> d & 255) as f64 / 255.0;
                if c <= 0.04045 { c / 12.92 } else { ((c + 0.055) / 1.055).powf(2.4) }
            };
            0.2126 * canal(16) + 0.7152 * canal(8) + 0.0722 * canal(0) + 0.05
        };
        (luz(a) / luz(b)).max(luz(b) / luz(a))
    }

    #[test]
    fn textos_legiveis_nos_dois_temas() {
        for claro in [false, true] {
            for cor in ["azul", "verde", "roxo", "ambar"] {
                let t = tema(cor, claro);
                for (a, b) in [(t.texto, t.fundo), (t.apagado, t.fundo), (t.aviso, t.fundo), (t.sobre, t.voz), (t.texto, t.neutro)] {
                    assert!(contraste(a, b) >= 4.5, "{cor}, claro {claro}: {a:06X} sobre {b:06X}");
                }
            }
        }
    }

    #[test]
    fn voo_sai_da_barra_e_termina_na_bolinha() {
        let (v, f) = (voo(0.0, 400.0), voo(1.0, 400.0));
        assert_eq!((v.anda, v.escala, v.larga, v.conteudo, v.verde, v.alfa), (0.0, 1.0, 400.0, 1.0, 0.0, 1.0));
        assert!((f.larga * f.escala - BOLINHA).abs() < 1e-9 && f.anda == 1.0 && f.verde == 1.0 && f.alfa < 1e-9);
        let quadros: Vec<_> = (0..=42).map(|q| voo(q as f64 / 42.0, 400.0)).collect();
        assert!(quadros.windows(2).all(|q| q[1].anda >= q[0].anda && q[1].larga <= q[0].larga && q[1].escala <= q[0].escala));
        assert!(quadros.iter().all(|q| q.conteudo == 0.0 || q.verde == 0.0), "o texto some antes de a cor mudar");
    }

    #[test]
    fn voo_dura_420_ms_e_volta_de_onde_parou() {
        let (mut p, mut quadros) = (0.0, 0);
        while p < 1.0 {
            p = voar(p, true, 0.01);
            quadros += 1;
        }
        assert!((42..=43).contains(&quadros), "{quadros}");
        let meio = voar(0.5, false, 0.01);
        assert!(meio < 0.5 && meio > 0.4, "sem salto: {meio}");
        assert_eq!(voar(0.01, false, 0.05), 0.0);
        assert!(voar(0.0, true, 9.0) < 0.2, "quadro atrasado não pula o caminho");
    }

    #[test]
    fn digito_que_muda_guarda_o_anterior() {
        let mut r = Relogio::default();
        r.acertar(9.9, 100.0);
        assert!(r.digitos.iter().all(|d| d.troca(100.0) == 1.0));
        r.acertar(10.0, 100.1);
        let visto: Vec<_> = r.digitos.iter().map(|d| (d.novo, d.antes, d.troca(100.1) == 1.0)).collect();
        assert_eq!(visto, [('0', '0', true), (':', ':', true), ('1', '0', false), ('0', '9', false)]);
        assert_eq!(tempo(754.0), "12:34");
    }
}

//! Medidas e contas da barra, sem nada de tela. Desenho aprovado em docs/features/barra-ditado/prototipo.html:
//! barras da voz que viram o carregamento e depois o ✓, fonte Manrope. Medidas em px a 96 dpi.

pub const ALTURA: f64 = 46.0;
pub const LARGURA: f64 = 320.0;
pub const LARGURA_MAX: f64 = 470.0; // mensagem de erro comprida; acima disso o texto ganha reticências
pub const LARGURA_PROC: f64 = 250.0;
pub const LARGURA_COLADO: f64 = 136.0;
pub const MARGEM: f64 = 19.0; // do nome do microfone e do tempo até a ponta da barra
pub const FITA_ESQ: f64 = 84.0; // da borda esquerda até as barras da voz
pub const COM_BANDEIRA: f64 = 31.0; // a bandeira do inglês e o respiro dela empurram o resto
pub const BARRA: f64 = 3.0;
const PASSO: f64 = 5.5;
const POR_SEGUNDO: f64 = 15.0; // barras novas por segundo
const QUANTAS: usize = 34; // barras que ficam enquanto escreve e que formam o ✓
const VOLTA_S: f64 = 1.35 / 0.95; // a luz percorre a gravação nesse tempo
pub const LETRA_S: f64 = 0.34;
pub const ENTRE_LETRAS_S: f64 = 0.016;
const DIGITO_S: f64 = 0.42;

pub const FUNDO_ALTO: u32 = 0x25272D;
pub const FUNDO_BAIXO: u32 = 0x141519;
pub const FIO: u32 = 0xFFFFFF;
pub const TEXTO: u32 = 0xF5F6F8;
pub const APAGADO: u32 = 0x9EA3AD;
pub const SOBRE: u32 = 0x0B0D12;
pub const CERTO: u32 = 0x5BE79A;
pub const AVISO: u32 = 0xF5B94A;
pub const ERRO: u32 = 0xFF6B76;

/// As barras vão da primeira cor (voz mais antiga) à segunda (agora).
pub type Cores = (u32, u32);

pub fn cores(nome: &str) -> Cores {
    match nome {
        "verde" => (0x2BC4D9, 0x5BE79A),
        "roxo" => (0xFF7AC6, 0xA78BFA),
        "ambar" => (0xFF7A6B, 0xF5B94A),
        _ => (0xA37AFF, 0x66BFFF),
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

/// Ponto do ✓, de u = 0 (ponta esquerda) a 1, em volta do centro dele.
fn no_certo(u: f64) -> (f64, f64) {
    let d = u * 20.6;
    if d < 7.1 {
        return (entre(-7.0, -2.0, d / 7.1), entre(0.5, 5.5, d / 7.1));
    }
    (entre(-2.0, 7.0, (d - 7.1) / 13.5), entre(5.5, -4.5, (d - 7.1) / 13.5))
}

/// Volume (rms de 0 a 32767) em altura de barra, em decibéis: microfone baixo também mexe as barras.
pub fn nivel(rms: f64) -> f64 {
    ((20.0 * rms.max(1.0).log10() - 18.0) / 50.0).clamp(0.0, 1.0).powf(1.5)
}

fn tempo(segundos: f64) -> String {
    let s = segundos.max(0.0) as u64;
    format!("{}:{:02}", s / 60, s % 60)
}

pub struct Traco {
    pub x: f64,
    pub y: f64, // do centro da barra
    pub altura: f64,
    pub cor: u32,
    pub alfa: f64,
}

/// As barras da voz: uma a cada 1/15 s, com o maior volume desse pedaço.
pub struct Gravacao {
    cores: Cores,
    barras: Vec<f64>,
    pico: f64,
}

impl Gravacao {
    pub fn nova(cores: Cores) -> Self {
        Gravacao { cores, barras: Vec::new(), pico: 0.0 }
    }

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

    /// Sempre QUANTAS; sem gravação (reanálise de um áudio guardado), barras iguais.
    fn ultimas(&self) -> impl Iterator<Item = (usize, f64, f64)> + '_ {
        let n = self.barras.len();
        let vazia = if n == 0 { 0.3 } else { 0.0 };
        (0..QUANTAS).map(move |i| {
            let v = if i + n < QUANTAS { vazia } else { self.barras[i + n - QUANTAS] };
            (i, i as f64 / (QUANTAS - 1) as f64, v)
        })
    }

    fn cor(&self, u: f64) -> u32 {
        mistura(self.cores.0, self.cores.1, u)
    }

    /// Gravando: a barra cresce na direita e some na esquerda.
    pub fn correndo(&self, t: f64, esq: f64, dir: f64, parado: bool) -> Vec<Traco> {
        let mut saida = Vec::new();
        for i in (0..self.barras.len()).rev() {
            let idade = t * POR_SEGUNDO - i as f64 - 1.0;
            let x = dir - idade * PASSO;
            if x < esq {
                break;
            }
            let u = ((x - esq) / (dir - esq)).min(1.0);
            let nasce = if parado { 1.0 } else { (idade / 3.2).clamp(0.0, 1.0) };
            let pulo = (1.0 - (1.0 - nasce).powi(3)) * (1.0 + 0.25 * (nasce * std::f64::consts::PI).sin());
            saida.push(Traco {
                x,
                y: 0.0,
                altura: 4.0 + self.barras[i] * 24.0 * pulo,
                cor: self.cor(u),
                alfa: (u * 4.0).min(1.0) * (nasce * 2.0).min(1.0),
            });
        }
        saida
    }

    /// A gravação se junta no meio e a luz passa por ela.
    pub fn escrevendo(&self, t: f64, centro: f64, parado: bool) -> Vec<Traco> {
        let luz = (t / VOLTA_S).fract() * 1.35 - 0.18;
        let meio = (QUANTAS - 1) as f64 / 2.0;
        self.ultimas()
            .map(|(i, u, v)| {
                let p = if parado { 1.0 } else { curva((t - u * 0.12) / 0.5) };
                let brilho = if parado { 0.6 } else { (-((u - luz) / 0.11).powi(2)).exp() };
                let i = i as f64;
                Traco {
                    x: centro + entre((i - QUANTAS as f64 / 2.0) * PASSO + 10.0, (i - meio) * PASSO, p),
                    y: 0.0,
                    altura: (4.0 + v * entre(24.0, 13.0, p)) * (1.0 + 0.75 * brilho),
                    cor: mistura(self.cor(u), 0xFFFFFF, 0.35 * brilho),
                    alfa: 0.55 + 0.45 * brilho,
                }
            })
            .collect()
    }

    /// As barras voam do meio da barra para o lugar delas no ✓.
    pub fn virando_certo(&self, t: f64, centro: f64, do_certo: f64, parado: bool) -> Vec<Traco> {
        let meio = (QUANTAS - 1) as f64 / 2.0;
        self.ultimas()
            .map(|(i, u, v)| {
                let p = if parado { 1.0 } else { suave((t - u * 0.12) / 0.38) };
                let (dx, dy) = no_certo(u);
                let lado = if i % 2 == 1 { 1.0 } else { -1.0 };
                Traco {
                    x: entre(centro + (i as f64 - meio) * PASSO, do_certo + dx, p),
                    y: dy * p - (p * std::f64::consts::PI).sin() * 6.0 * lado,
                    altura: entre(4.0 + v * 13.0, 2.6, p),
                    cor: mistura(self.cor(u), CERTO, p),
                    alfa: entre(0.55, 1.0, p),
                }
            })
            .collect()
    }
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
        assert!(nivel(60.0) > 0.1 && nivel(600.0) > nivel(60.0));
        assert_eq!(nivel(32767.0), 1.0);
    }

    #[test]
    fn barras_entram_pela_direita_e_ficam_na_area() {
        let mut g = Gravacao::nova(cores("azul"));
        for q in 0..600 {
            let t = q as f64 / 60.0;
            g.ouvir(0.5);
            g.avancar(t);
            for b in g.correndo(t, 84.0, 260.0, false) {
                assert!((84.0..=260.0 + PASSO).contains(&b.x) && (0.0..=1.0).contains(&b.alfa));
            }
        }
        assert_eq!(g.barras.len(), 149);
    }

    #[test]
    fn as_mesmas_barras_escrevem_e_viram_o_certo() {
        for gravou in [0.0, 1.0, 20.0] {
            let mut g = Gravacao::nova(cores("verde"));
            g.ouvir(0.8);
            g.avancar(gravou);
            assert_eq!(g.escrevendo(0.3, 125.0, false).len(), QUANTAS);
            let fim = g.virando_certo(2.0, 68.0, 40.0, false);
            assert_eq!(fim.len(), QUANTAS);
            assert!(fim.iter().all(|b| b.cor == CERTO && (b.x - 40.0).abs() <= 7.01 && b.y.abs() <= 5.51));
        }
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

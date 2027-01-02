//! O desenho da barra em cada estado, sobre um bitmap do Windows. Não sabe de janela nem de onde vêm os pedidos.
use std::ptr::null_mut;

use windows_sys::Win32::Graphics::Gdi::{
    CreateCompatibleDC, CreateDIBSection, DeleteDC, DeleteObject, SelectObject, BITMAPINFO, BITMAPINFOHEADER, HBITMAP, HDC,
};

use crate::contas::*;
use crate::gdip::{Fontes, Peso, Tela};
use crate::pedido::{Aviso, Estado};
use Peso::{Forte, Medio};

pub const SOMBRA: f64 = 22.0; // px em volta da barra para a sombra
const SEM_VOZ: &str = "Não ouço sua voz";

/// O que está sendo mostrado.
pub struct Cena {
    pub aviso: Aviso,
    pub calmo: bool, // "Efeitos de animação" desligado no Windows
    pub larga: f64,
    pub voz: Option<bool>, // None = ainda não deu para saber
    pub volume: f64,
    pub sobre: bool,
    pub apertado: bool,
    tema: Tema,
    gravacao: Gravacao,
    relogio: Relogio,
    pub sem_faixa: bool, // não havia barras na tela ("Copiado", colar último): o selo nasce sozinho
    calada: Option<f64>, // desde quando mostra "Não ouço sua voz"
}

impl Cena {
    pub fn nova() -> Self {
        Cena {
            aviso: Aviso::default(),
            calmo: false,
            larga: 0.0,
            voz: None,
            volume: 0.0,
            sobre: false,
            apertado: false,
            tema: tema("", false),
            gravacao: Gravacao::default(),
            relogio: Relogio::default(),
            sem_faixa: false,
            calada: None,
        }
    }

    pub fn recomecar(&mut self, tema: Tema) {
        self.tema = tema;
        self.gravacao = Gravacao::default();
        self.relogio = Relogio::default();
        self.voz = None;
        self.volume = 0.0;
        self.calada = None;
    }
}

fn rotulo(estado: Estado) -> &'static str {
    if estado == Estado::SemCampo { "Copiar" } else { "Reanalisar" }
}

/// O bitmap do Windows em que a Tela desenha.
struct Memoria {
    dc: HDC,
    bitmap: HBITMAP,
}

impl Drop for Memoria {
    fn drop(&mut self) {
        // SAFETY: cada objeto é liberado uma vez, e nada mais os usa.
        unsafe {
            DeleteDC(self.dc);
            DeleteObject(self.bitmap);
        }
    }
}

pub struct Desenho {
    tela: Tela, // antes da memória: o Rust solta os campos nesta ordem, e a Tela desenha no bitmap
    memoria: Memoria,
    bits: *mut u32,
    pub w: i32,
    pub h: i32,
    pub k: f64,
    corpo: Vec<u32>,
    corpo_de: Option<(i64, u32, u32)>,
    bandeira: (usize, usize, Vec<[f32; 4]>),
    casas: (f64, f64), // largura de um dígito do tempo (igual para todos: não treme) e dos dois-pontos
    pub area_botao: [f64; 4], // em px da janela
}

impl Desenho {
    pub fn novo(k: f64, fontes: Fontes) -> Self {
        let lado = |px: f64| ((px + 2.0 * SOMBRA) * k).round() as i32;
        let (w, h) = (lado(LARGURA_MAX), lado(ALTURA));
        // SAFETY: BITMAPINFO é só dados, zero é um valor válido.
        let mut bi: BITMAPINFO = unsafe { std::mem::zeroed() };
        bi.bmiHeader.biSize = std::mem::size_of::<BITMAPINFOHEADER>() as u32;
        bi.bmiHeader.biWidth = w;
        bi.bmiHeader.biHeight = -h; // linha 0 no alto
        bi.bmiHeader.biPlanes = 1;
        bi.bmiHeader.biBitCount = 32;
        let mut bits = null_mut();
        // SAFETY: o DIB tem w * h pixels de 32 bits e vive até a Memoria ser solta, depois da Tela.
        unsafe {
            let dc = CreateCompatibleDC(null_mut());
            let bitmap = CreateDIBSection(dc, &bi, 0, &mut bits, null_mut(), 0);
            assert!(!bits.is_null(), "sem memória para o bitmap da barra");
            SelectObject(dc, bitmap);
            let mut tela = Tela::nova(bits.cast(), w, h, fontes);
            let mut casa = |c: char| tela.medir(&c.to_string(), Forte, 15.0 * k).0 / k;
            let casas = (('0'..='9').map(&mut casa).fold(0.0, f64::max), casa(':'));
            Desenho {
                tela,
                memoria: Memoria { dc, bitmap },
                bits: bits.cast(),
                w,
                h,
                k,
                corpo: vec![0; (w * h) as usize],
                corpo_de: None,
                bandeira: bandeira(k),
                casas,
                area_botao: [0.0; 4],
            }
        }
    }

    pub fn dc(&self) -> HDC {
        self.memoria.dc
    }

    fn pixels(&mut self) -> &mut [u32] {
        // SAFETY: memória do DIB, com exatamente este tamanho; `&mut self` garante acesso único.
        unsafe { std::slice::from_raw_parts_mut(self.bits, (self.w * self.h) as usize) }
    }

    /// Largura do texto, em px do desenho.
    fn medir(&mut self, texto: &str, peso: Peso, px: f64) -> f64 {
        let k = self.k;
        self.tela.medir(texto, peso, px * k).0 / k
    }

    fn caber(&mut self, texto: &str, px: f64, largura: f64) -> String {
        let k = self.k;
        self.tela.caber(texto, Medio, px * k, largura * k)
    }

    /// Largura da barra para o aviso, em px do desenho.
    pub fn largura(&mut self, aviso: &Aviso) -> f64 {
        let extra = if aviso.ingles { COM_BANDEIRA } else { 0.0 };
        let texto = self.medir(&aviso.texto, Medio, 14.0);
        match aviso.estado {
            Estado::Escrevendo => LARGURA_PROC + extra,
            Estado::Colado => LARGURA_COLADO.max(texto + SELO_TEXTO + 2.0 * 26.0),
            Estado::Erro => (texto + 2.0 * 24.0).clamp(200.0, LARGURA_MAX),
            Estado::NaoOuvi | Estado::SemCampo => {
                20.0 + texto + if aviso.botao { 14.0 + self.largura_botao(aviso.estado) + 7.0 } else { 20.0 }
            }
            Estado::Gravando | Estado::Parada => LARGURA + extra,
        }
    }

    fn largura_botao(&mut self, estado: Estado) -> f64 {
        self.medir(rotulo(estado), Forte, 13.0) + 26.0
    }

    /// Um quadro: `t` conta do começo do estado, `agora` é o relógio do programa.
    pub fn quadro(&mut self, cena: &mut Cena, t: f64, agora: f64) {
        let tema = cena.tema;
        self.corpo(cena.larga, tema.fundo, if cena.aviso.estado == Estado::Erro { tema.erro } else { tema.fio });
        match cena.aviso.estado {
            Estado::Gravando => self.gravando(cena, t, agora),
            Estado::Escrevendo => {
                let centro = (self.inicio(cena, t) + cena.larga) / 2.0;
                self.barras(cena, &cena.gravacao.escrevendo(t, centro, &tema, cena.calmo));
            }
            Estado::Colado => {
                if !cena.sem_faixa {
                    self.barras(cena, &cena.gravacao.juntando(t, cena.larga / 2.0, &tema, cena.calmo));
                }
                self.selo(cena, t);
            }
            Estado::NaoOuvi | Estado::SemCampo => self.com_botao(cena, t),
            Estado::Erro => {
                let texto = self.caber(&cena.aviso.texto, 14.0, LARGURA_MAX - 40.0); // pela largura final
                self.centrado(cena, &texto, t);
            }
            Estado::Parada => {}
        }
        self.tela.terminar();
    }

    /// Cápsula de cor chapada, com fio de 1 px e sombra.
    fn corpo(&mut self, larga: f64, fundo: u32, fio: u32) {
        let chave = ((larga * 4.0).round() as i64, fundo, fio);
        if self.corpo_de != Some(chave) {
            self.corpo_de = Some(chave);
            let (w, h, k) = (self.w as usize, self.h as usize, self.k as f32);
            let r = ALTURA as f32 * k / 2.0;
            let meia = larga as f32 * k / 2.0 - r;
            let canal = |cor: u32, d: u32| (cor >> d & 255) as f32;
            for y in 0..h {
                let dy = y as f32 + 0.5 - h as f32 / 2.0;
                let linha = &mut self.corpo[y * w..(y + 1) * w];
                for x in 0..w.div_ceil(2) {
                    let qx = (w as f32 / 2.0 - x as f32 - 0.5 - meia).max(0.0);
                    let d = (qx * qx + dy * dy).sqrt() - r;
                    let sombra = (qx * qx + (dy - 4.0 * k).powi(2)).sqrt() - r;
                    let dentro = (0.5 - d).clamp(0.0, 1.0);
                    let no_fio = (d + k.max(1.0) + 0.5).clamp(0.0, 1.0);
                    let escuro = 0.38 * (0.5 - sombra / (14.0 * k)).clamp(0.0, 1.0).powi(2) * (1.0 - dentro);
                    let mut pixel = (((dentro + escuro) * 255.0) as u32) << 24;
                    for d in [0u32, 8, 16] {
                        let chapado = canal(fundo, d);
                        pixel |= (((chapado + (canal(fio, d) - chapado) * no_fio) * dentro) as u32) << d;
                    }
                    linha[x] = pixel; // a cápsula é simétrica
                    linha[w - 1 - x] = pixel;
                }
            }
        }
        let corpo = std::mem::take(&mut self.corpo);
        self.pixels().copy_from_slice(&corpo);
        self.corpo = corpo;
    }

    // o conteúdo de cada estado; x conta da ponta esquerda da barra, em px do desenho
    fn x(&self, larga: f64, x: f64) -> f64 {
        self.w as f64 / 2.0 + (x - larga / 2.0) * self.k
    }

    #[allow(clippy::too_many_arguments)]
    fn escrever(&mut self, larga: f64, texto: &str, x: f64, peso: Peso, px: f64, rgb: u32, alfa: f64, desce: f64) {
        let (x, meio, px) = (self.x(larga, x), self.h as f64 / 2.0 + desce * self.k, px * self.k);
        self.tela.texto(texto, x, meio, peso, px, rgb, alfa);
    }

    /// O texto entra letra por letra, de baixo para cima; depois é desenhado inteiro.
    fn subindo(&mut self, cena: &Cena, texto: &str, (x, y): (f64, f64), px: f64, rgb: u32, t: f64) {
        if cena.calmo || t > LETRA_S + texto.chars().count() as f64 * ENTRE_LETRAS_S {
            return self.escrever(cena.larga, texto, x, Medio, px, rgb, 1.0, y);
        }
        for (i, (byte, letra)) in texto.char_indices().enumerate() {
            let p = curva((t - i as f64 * ENTRE_LETRAS_S) / LETRA_S);
            if p > 0.0 {
                let antes = if i > 0 { self.medir(&texto[..byte], Medio, px) } else { 0.0 };
                let fim = byte + letra.len_utf8();
                self.escrever(cena.larga, &texto[byte..fim], x + antes, Medio, px, rgb, p, y + (1.0 - p) * 9.0);
            }
        }
    }

    fn centrado(&mut self, cena: &Cena, texto: &str, t: f64) {
        let largo = self.medir(texto, Medio, 14.0);
        let x = ((cena.larga - largo) / 2.0).max(20.0); // a barra ainda crescendo: o começo do texto não sai dela
        self.subindo(cena, texto, (x, 0.0), 14.0, cena.tema.texto, t);
    }

    fn barras(&mut self, cena: &Cena, barras: &[Traco]) {
        let (k, meio) = (self.k, self.h as f64 / 2.0);
        for b in barras {
            if b.x <= 8.0 || b.x >= cena.larga - 8.0 {
                continue; // a barra encolhe mais rápido do que elas se juntam
            }
            let meia = (b.altura - b.largo).max(0.0) / 2.0 * k;
            let (x, y) = (self.x(cena.larga, b.x), meio + b.y * k);
            self.tela.linha((x, y - meia), (x, y + meia + 0.01), b.largo * k, b.cor, 1.0);
        }
    }

    /// O selo verde nasce no meio, risca o ✓ e abre espaço: o texto sai de trás dele. Os dois ficam centrados na barra.
    fn selo(&mut self, cena: &Cena, t: f64) {
        let (tema, k, meio) = (cena.tema, self.k, self.h as f64 / 2.0);
        let s = selo(t, cena.calmo);
        let inicio = (cena.larga - SELO_TEXTO - self.medir(&cena.aviso.texto, Medio, 14.0)) / 2.0;
        let centro = entre(cena.larga / 2.0, inicio + SELO, s.abre);
        if s.abre > 0.0 {
            self.tela.recorte(Some(self.x(cena.larga, centro + SELO + 1.0)));
            let x = entre(inicio, inicio + SELO_TEXTO, s.abre);
            self.escrever(cena.larga, &cena.aviso.texto, x, Medio, 14.0, tema.texto, s.abre, 0.0);
            self.tela.recorte(None);
        }
        if s.raio > 0.0 {
            let x = self.x(cena.larga, centro);
            self.tela.linha((x, meio), (x, meio + 0.01), 2.0 * s.raio * k, tema.certo, 1.0);
            let na_tela = |(dx, dy): (f64, f64)| (x + dx * k, meio + dy * k);
            for par in s.certo().windows(2) {
                self.tela.linha(na_tela(par[0]), na_tela(par[1]), CERTO_TRACO * k, tema.fundo, 1.0);
            }
        }
    }

    /// Desenha a bandeira do inglês e devolve o espaço que ela tomou.
    fn inicio(&mut self, cena: &Cena, t: f64) -> f64 {
        if !cena.aviso.ingles {
            return 0.0;
        }
        let forca = if cena.calmo { 1.0 } else { (t / 0.16).clamp(0.0, 1.0) as f32 };
        let (bw, bh, bandeira) = std::mem::take(&mut self.bandeira);
        let w = self.w as usize;
        let (x0, y0) = (self.x(cena.larga, MARGEM).round() as usize, (self.h as usize - bh) / 2);
        let pixels = self.pixels();
        for (i, cor) in bandeira.iter().enumerate() {
            let p = &mut pixels[(y0 + i / bw) * w + x0 + i % bw];
            let fundo = 1.0 - cor[3] * forca;
            let canal = |c: f32, d: u32| ((c * forca * 255.0 + (*p >> d & 255) as f32 * fundo) as u32) << d;
            *p = canal(cor[0], 16) | canal(cor[1], 8) | canal(cor[2], 0) | canal(cor[3], 24);
        }
        self.bandeira = (bw, bh, bandeira);
        COM_BANDEIRA
    }

    fn gravando(&mut self, cena: &mut Cena, t: f64, agora: f64) {
        let extra = self.inicio(cena, t);
        let (esq, dir) = (FITA_ESQ + extra, cena.larga - self.tempo(cena, t, agora) - 12.0);
        let nome = self.caber(&cena.aviso.microfone, 13.0, FITA_ESQ - MARGEM - 4.0);
        self.subindo(cena, &nome, (MARGEM + extra, 0.0), 13.0, cena.tema.apagado, t);
        cena.gravacao.ouvir(nivel(std::mem::take(&mut cena.volume)));
        cena.gravacao.avancar(t);
        if cena.voz == Some(false) {
            let desde = *cena.calada.get_or_insert(agora);
            let largo = self.medir(SEM_VOZ, Medio, 13.0);
            self.subindo(cena, SEM_VOZ, ((esq + dir - largo) / 2.0, -4.0), 13.0, cena.tema.aviso, agora - desde);
            // embaixo do aviso, a mesma faixa vazia, em pontinhos
            let vazia = Gravacao::default().correndo(esq, dir, cena.tema.aviso).into_iter();
            self.barras(cena, &vazia.map(|b| Traco { y: 12.0, largo: 2.5, altura: 2.5, ..b }).collect::<Vec<_>>());
        } else {
            cena.calada = None;
            self.barras(cena, &cena.gravacao.correndo(esq, dir, cena.tema.voz));
        }
    }

    /// Escreve o tempo na direita e devolve o espaço que ele tomou.
    fn tempo(&mut self, cena: &mut Cena, t: f64, agora: f64) -> f64 {
        cena.relogio.acertar(t, agora);
        let (passo, pontos) = self.casas;
        let mut x = cena.larga - MARGEM;
        for d in cena.relogio.digitos.iter().rev() {
            let casa = if d.novo == ':' { pontos } else { passo };
            x -= casa;
            let p = if cena.calmo { 1.0 } else { d.troca(agora) };
            let trocas = [(d.novo, p, (1.0 - p) * 13.0), (d.antes, 1.0 - p, -p * 13.0)];
            for (letra, alfa, desce) in trocas.into_iter().filter(|t| t.1 > 0.0) {
                let letra = letra.to_string();
                let largo = self.medir(&letra, Forte, 15.0);
                self.escrever(cena.larga, &letra, x + (casa - largo) / 2.0, Forte, 15.0, cena.tema.texto, alfa, desce);
            }
        }
        cena.larga - x
    }

    fn com_botao(&mut self, cena: &Cena, t: f64) {
        let (texto, tema) = (&cena.aviso.texto, cena.tema);
        if !cena.aviso.botao {
            return self.centrado(cena, texto, t);
        }
        self.subindo(cena, texto, (20.0, 0.0), 14.0, tema.texto, t);
        let largo = self.largura_botao(cena.aviso.estado);
        let (x, meio) = (cena.larga - 7.0 - largo, self.h as f64 / 2.0);
        let p = if cena.calmo { 1.0 } else { curva((t - 0.16) / 0.4) };
        let alto = 32.0 * (0.85 + 0.15 * p) * if cena.apertado { 0.96 } else { 1.0 };
        let realce = if cena.apertado {
            0.3
        } else if cena.sobre {
            0.14
        } else {
            0.0
        };
        let (de, ate) = (self.x(cena.larga, x + 16.0), self.x(cena.larga, x + largo - 16.0));
        let grossura = alto * self.k;
        self.tela.linha((de, meio), (ate, meio), grossura, mistura(tema.voz, tema.texto, realce), p);
        self.escrever(cena.larga, rotulo(cena.aviso.estado), x + 13.0, Forte, 13.0, tema.sobre, p, 0.0);
        let meia = 16.0 * self.k;
        self.area_botao = [de - meia, meio - meia, ate + meia, meio + meia];
    }
}

/// Bandeira dos EUA de 23 x 12 px (RGBA de 0 a 1, cor pré-multiplicada), desenhada 4x maior e reduzida.
/// A luz do Linux usa a mesma, em app/bandeira.py.
fn bandeira(k: f64) -> (usize, usize, Vec<[f32; 4]>) {
    const S: usize = 4;
    let (largo, alto) = ((23.0 * k).round() as usize, (12.0 * k).round() as usize);
    let (w, h) = ((largo * S) as f32, (alto * S) as f32);
    let (ch, cw) = (h * 4.0 / 7.0, w * 0.4);
    let (s, r) = (S as f32, (2.0 * S as f64 * k).round() as f32);
    let mut saida = vec![[0.0f32; 4]; largo * alto];
    for j in 0..alto * S {
        for i in 0..largo * S {
            let (x, y) = (i as f32, j as f32);
            let dx = (r - x).max(x - (w - 1.0 - r)).max(0.0);
            let dy = (r - y).max(y - (h - 1.0 - r)).max(0.0);
            let canto = dx * dx + dy * dy;
            if canto > r * r {
                continue;
            }
            // 7 listras: as 13 reais viram rosa em 12 px
            let mut cor = if (y * 7.0 / h) as u32 % 2 == 0 { [0.70, 0.13, 0.20] } else { [1.0; 3] };
            if y < ch && x < cw {
                // estrelas como pontos: 3 linhas x 4 colunas, legíveis nesse tamanho
                let (ey, ex) = ((y / ch * 3.0).fract() - 0.5, (x / cw * 4.0).fract() - 0.5);
                cor = if ey * ey + ex * ex < 0.06 { [1.0; 3] } else { [0.24, 0.23, 0.43] };
            }
            // contorno escuro de 1 px: a listra branca não some em fundo claro
            if canto > (r - s) * (r - s) || x < s || x >= w - s || y < s || y >= h - s {
                cor = cor.map(|c| c * 0.55);
            }
            let p = &mut saida[j / S * largo + i / S];
            let peso = 0.85 / (S * S) as f32;
            for (soma, c) in p.iter_mut().zip([cor[0], cor[1], cor[2], 1.0]) {
                *soma += c * peso;
            }
        }
    }
    (largo, alto, saida)
}

#[cfg(test)]
mod testes {
    use super::*;

    fn cena(estado: Estado, texto: &str, botao: bool, ingles: bool) -> Cena {
        let mut c = Cena::nova();
        c.aviso = Aviso { estado, botao, ingles, texto: texto.into(), microfone: "Realtek".into(), ..Default::default() };
        c
    }

    /// Pixels do desenho que têm exatamente esta cor, opacos.
    fn da_cor(d: &mut Desenho, rgb: u32) -> usize {
        d.pixels().iter().filter(|p| **p == 0xFF000000 | rgb).count()
    }

    #[test]
    fn todos_os_estados_desenham_em_qualquer_escala() {
        let fontes = Fontes::carregar();
        for k in [0.85, 1.0, 1.5, 2.5] {
            let mut d = Desenho::novo(k, fontes);
            let casos = [
                (Estado::Gravando, "", false),
                (Estado::Escrevendo, "", false),
                (Estado::Colado, "Colado", false),
                (Estado::SemCampo, "Nenhum campo de texto", true),
                (Estado::NaoOuvi, "Não ouvi sua voz", true),
                (Estado::Erro, "Sem internet: o áudio ficou guardado e dá para reanalisar pelo menu do ícone", false),
            ];
            for (estado, texto, botao) in casos {
                for ingles in [false, true] {
                    let mut c = cena(estado, texto, botao, ingles);
                    c.larga = d.largura(&c.aviso);
                    assert!((LARGURA_COLADO..=LARGURA_MAX).contains(&c.larga), "{estado:?}: {}", c.larga);
                    for q in 0..90 {
                        c.volume = 0.4;
                        d.quadro(&mut c, q as f64 / 60.0, 50.0 + q as f64 / 60.0);
                    }
                    let corpo = d.corpo.clone();
                    let mudou = d.pixels().iter().zip(&corpo).filter(|(a, b)| a != b).count();
                    assert!(mudou > 100, "{estado:?} a {k}: nada escrito sobre o corpo");
                    assert_eq!(d.pixels()[0], 0, "o canto da janela é transparente");
                }
            }
        }
    }

    #[test]
    fn nao_ouvi_tem_botao_so_quando_pedido() {
        let mut d = Desenho::novo(1.0, Fontes::carregar());
        for (botao, claro) in [(true, false), (false, false), (false, true), (true, true)] {
            let mut c = cena(Estado::NaoOuvi, "Não ouvi sua voz", botao, false);
            c.recomecar(tema("verde", claro));
            c.larga = d.largura(&c.aviso);
            d.quadro(&mut c, 2.0, 2.0);
            assert_eq!(da_cor(&mut d, c.tema.voz) > 800, botao);
            assert!(da_cor(&mut d, c.tema.fundo) > 3000, "bloco no tema do Windows, claro: {claro}");
        }
        let [x0, y0, x1, y1] = d.area_botao;
        assert!(x1 - x0 > 60.0 && y1 - y0 == 32.0);
    }

    #[test]
    fn copiado_nasce_sem_as_barras_da_gravacao() {
        let mut d = Desenho::novo(1.0, Fontes::carregar());
        for sem_faixa in [false, true] {
            let mut c = cena(Estado::Colado, "Copiado", false, false);
            c.larga = d.largura(&c.aviso);
            c.sem_faixa = sem_faixa;
            d.quadro(&mut c, 0.05, 0.05);
            assert_eq!(da_cor(&mut d, c.tema.voz) > 0, !sem_faixa);
            d.quadro(&mut c, 1.0, 1.0);
            assert!(da_cor(&mut d, c.tema.certo) > 200 && da_cor(&mut d, c.tema.voz) == 0, "selo cheio, sem barra");
        }
    }

    #[test]
    fn sem_voz_troca_as_barras_pelo_aviso() {
        let mut d = Desenho::novo(1.0, Fontes::carregar());
        let mut c = cena(Estado::Gravando, "", false, false);
        c.larga = LARGURA;
        c.voz = Some(false);
        for q in 0..120 {
            d.quadro(&mut c, q as f64 / 60.0, q as f64 / 60.0);
        }
        assert!(da_cor(&mut d, c.tema.aviso) > 20 && da_cor(&mut d, c.tema.voz) == 0);
    }
}

//! Tudo o que é GPU: dispositivo, swapchain de composição, árvore do DirectComposition e o desenho da barra.
//! Desenha em unidades de 96 dpi (o Direct2D escala). Pincel, formatos e layouts são criados uma vez só.
use windows::core::{w, Interface, Result, HRESULT};
use windows::Foundation::Numerics::Matrix3x2;
use windows::Win32::Foundation::{HANDLE, HMODULE, HWND};
use windows::Win32::Graphics::Direct2D::Common::*;
use windows::Win32::Graphics::Direct2D::*;
use windows::Win32::Graphics::Direct3D::*;
use windows::Win32::Graphics::Direct3D11::*;
use windows::Win32::Graphics::DirectComposition::*;
use windows::Win32::Graphics::DirectWrite::*;
use windows::Win32::Graphics::Dxgi::Common::*;
use windows::Win32::Graphics::Dxgi::*;

use crate::contas::*;

pub const SOMBRA: f64 = 22.0;
pub const LARGO_JANELA: f64 = LARGURA + 2.0 * SOMBRA;
pub const ALTO_JANELA: f64 = ALTURA + 2.0 * SOMBRA;

static MEDIA: &[u8] = include_bytes!("../../barra/fontes/manrope_medium.ttf");
static FORTE: &[u8] = include_bytes!("../../barra/fontes/manrope_semibold.ttf");

/// Texto já montado: o layout e o tamanho dele.
struct Texto {
    layout: IDWriteTextLayout,
    largo: f32,
    alto: f32,
}

struct Escrita {
    dw: IDWriteFactory5,
    nome: IDWriteTextFormat,
    tempo: IDWriteTextFormat,
}

impl Escrita {
    fn nova() -> Result<Self> {
        // SAFETY: as fontes são estáticas e o carregador fica registrado até o fim do processo.
        unsafe {
            let dw: IDWriteFactory5 = DWriteCreateFactory(DWRITE_FACTORY_TYPE_SHARED)?;
            let carregador = dw.CreateInMemoryFontFileLoader()?;
            dw.RegisterFontFileLoader(&carregador)?;
            let montador = dw.CreateFontSetBuilder()?;
            for ttf in [MEDIA, FORTE] {
                let arquivo = carregador.CreateInMemoryFontFileReference(&dw, ttf.as_ptr().cast(), ttf.len() as u32, None)?;
                montador.AddFontFile(&arquivo)?;
            }
            let colecao = dw.CreateFontCollectionFromFontSet(&montador.CreateFontSet()?)?;
            let (mut indice, mut existe) = (0, Default::default());
            colecao.FindFamilyName(w!("Manrope"), &mut indice, &mut existe)?;
            if !existe.as_bool() {
                eprintln!("aviso: a família Manrope não apareceu no font set");
            }
            let formato = |peso, px| -> Result<IDWriteTextFormat> {
                let f = dw.CreateTextFormat(
                    w!("Manrope"),
                    &colecao,
                    peso,
                    DWRITE_FONT_STYLE_NORMAL,
                    DWRITE_FONT_STRETCH_NORMAL,
                    px,
                    w!("pt-br"),
                )?;
                f.SetWordWrapping(DWRITE_WORD_WRAPPING_NO_WRAP)?;
                Ok(f)
            };
            let nome = formato(DWRITE_FONT_WEIGHT_MEDIUM, 13.0)?;
            let tempo = formato(DWRITE_FONT_WEIGHT_SEMI_BOLD, 15.0)?;
            Ok(Escrita { dw, nome, tempo })
        }
    }

    fn texto(&self, texto: &str, formato: &IDWriteTextFormat) -> Result<Texto> {
        let largo: Vec<u16> = texto.encode_utf16().collect();
        // SAFETY: o layout copia o texto.
        unsafe {
            let layout = self.dw.CreateTextLayout(&largo, formato, 1000.0, 100.0)?;
            let mut m = DWRITE_TEXT_METRICS::default();
            layout.GetMetrics(&mut m)?;
            Ok(Texto { layout, largo: m.widthIncludingTrailingWhitespace, alto: m.height })
        }
    }
}

/// O nome do microfone: inteiro, e letra por letra para a entrada.
struct Nome {
    texto: String,
    inteiro: Texto,
    letras: Vec<(f32, Texto)>,
}

pub struct Grafico {
    d2d: ID2D1DeviceContext,
    swap: IDXGISwapChain2,
    pub vez: HANDLE, // o waitable object da swapchain
    dcomp: IDCompositionDevice,
    _alvo: IDCompositionTarget,
    _visual: IDCompositionVisual,
    grupo: IDCompositionEffectGroup,
    opacidade: f32,
    pincel: ID2D1SolidColorBrush,
    corpo: Option<ID2D1Bitmap1>,
    escrita: Escrita,
    digitos: Vec<Texto>, // 0 a 9 e ':'
    passo: f32,
    nome: Option<Nome>,
    k: f64,
    tam: (u32, u32),
}

fn cor(rgb: u32, alfa: f64) -> D2D1_COLOR_F {
    let c = |d: u32| (rgb >> d & 255) as f32 / 255.0;
    D2D1_COLOR_F { r: c(16), g: c(8), b: c(0), a: alfa.clamp(0.0, 1.0) as f32 }
}

fn pixels(k: f64) -> (u32, u32) {
    ((LARGO_JANELA * k).round() as u32, (ALTO_JANELA * k).round() as u32)
}

fn dispositivo() -> Result<ID3D11Device> {
    let criar = |tipo| {
        let mut d = None;
        // SAFETY: ponteiro local para o resultado.
        unsafe {
            D3D11CreateDevice(
                None,
                tipo,
                HMODULE::default(),
                D3D11_CREATE_DEVICE_BGRA_SUPPORT,
                None,
                D3D11_SDK_VERSION,
                Some(&mut d),
                None,
                None,
            )
        }
        .map(|_| d.expect("dispositivo D3D11"))
    };
    criar(D3D_DRIVER_TYPE_HARDWARE).or_else(|e| {
        eprintln!("aviso: sem dispositivo de hardware ({e}); usando WARP");
        criar(D3D_DRIVER_TYPE_WARP)
    })
}

impl Grafico {
    pub fn novo(hwnd: HWND, k: f64) -> Result<Self> {
        let d3d = dispositivo()?;
        let tam = pixels(k);
        // SAFETY: descritores locais; os objetos COM se liberam sozinhos.
        unsafe {
            let dxgi: IDXGIDevice = d3d.cast()?;
            let fabrica: IDXGIFactory2 = dxgi.GetAdapter()?.GetParent()?;
            let desc = DXGI_SWAP_CHAIN_DESC1 {
                Width: tam.0,
                Height: tam.1,
                Format: DXGI_FORMAT_B8G8R8A8_UNORM,
                SampleDesc: DXGI_SAMPLE_DESC { Count: 1, Quality: 0 },
                BufferUsage: DXGI_USAGE_RENDER_TARGET_OUTPUT,
                BufferCount: 2,
                Scaling: DXGI_SCALING_STRETCH,
                SwapEffect: DXGI_SWAP_EFFECT_FLIP_SEQUENTIAL,
                AlphaMode: DXGI_ALPHA_MODE_PREMULTIPLIED,
                Flags: DXGI_SWAP_CHAIN_FLAG_FRAME_LATENCY_WAITABLE_OBJECT.0 as u32,
                ..Default::default()
            };
            let swap: IDXGISwapChain2 = fabrica.CreateSwapChainForComposition(&d3d, &desc, None)?.cast()?;
            swap.SetMaximumFrameLatency(1)?;
            let vez = swap.GetFrameLatencyWaitableObject();

            let fab2d: ID2D1Factory1 = D2D1CreateFactory(D2D1_FACTORY_TYPE_SINGLE_THREADED, None)?;
            let d2d = fab2d.CreateDevice(&dxgi)?.CreateDeviceContext(D2D1_DEVICE_CONTEXT_OPTIONS_NONE)?;
            d2d.SetTextAntialiasMode(D2D1_TEXT_ANTIALIAS_MODE_GRAYSCALE); // ClearType não vale sobre transparência
            let pincel = d2d.CreateSolidColorBrush(&cor(0, 1.0), None)?;

            let dcomp: IDCompositionDevice = DCompositionCreateDevice(&dxgi)?;
            let alvo = dcomp.CreateTargetForHwnd(hwnd, true)?;
            let visual = dcomp.CreateVisual()?;
            let grupo = dcomp.CreateEffectGroup()?;
            visual.SetContent(&swap)?;
            visual.SetEffect(&grupo)?;
            alvo.SetRoot(&visual)?;
            dcomp.Commit()?;

            let escrita = Escrita::nova()?;
            let digitos = "0123456789:"
                .chars()
                .map(|c| escrita.texto(&c.to_string(), &escrita.tempo))
                .collect::<Result<Vec<_>>>()?;
            let passo = digitos[..10].iter().map(|d| d.largo).fold(0.0, f32::max);
            let mut g = Grafico {
                d2d,
                swap,
                vez,
                dcomp,
                _alvo: alvo,
                _visual: visual,
                grupo,
                opacidade: 1.0,
                pincel,
                corpo: None,
                escrita,
                digitos,
                passo,
                nome: None,
                k,
                tam,
            };
            g.preparar()?;
            Ok(g)
        }
    }

    pub fn tamanho(&self) -> (i32, i32) {
        (self.tam.0 as i32, self.tam.1 as i32)
    }

    /// Mudou a escala da tela ou o tamanho da barra.
    pub fn escala(&mut self, k: f64) -> Result<()> {
        if k == self.k {
            return Ok(());
        }
        (self.k, self.tam) = (k, pixels(k));
        // SAFETY: o alvo é solto antes do ResizeBuffers.
        unsafe {
            self.d2d.SetTarget(None);
            self.swap.ResizeBuffers(
                2,
                self.tam.0,
                self.tam.1,
                DXGI_FORMAT_B8G8R8A8_UNORM,
                DXGI_SWAP_CHAIN_FLAG_FRAME_LATENCY_WAITABLE_OBJECT,
            )?;
        }
        self.preparar()
    }

    /// Alvo do desenho (no D3D11 o buffer 0 é sempre o de trás) e a cápsula com sombra, calculada uma vez.
    fn preparar(&mut self) -> Result<()> {
        let dpi = (96.0 * self.k) as f32;
        let formato = D2D1_PIXEL_FORMAT { format: DXGI_FORMAT_B8G8R8A8_UNORM, alphaMode: D2D1_ALPHA_MODE_PREMULTIPLIED };
        // SAFETY: o bitmap do corpo tem exatamente w * h pixels, como o vetor.
        unsafe {
            let fundo: IDXGISurface = self.swap.GetBuffer(0)?;
            let alvo = self.d2d.CreateBitmapFromDxgiSurface(
                &fundo,
                Some(&D2D1_BITMAP_PROPERTIES1 {
                    pixelFormat: formato,
                    dpiX: dpi,
                    dpiY: dpi,
                    bitmapOptions: D2D1_BITMAP_OPTIONS_TARGET | D2D1_BITMAP_OPTIONS_CANNOT_DRAW,
                    ..Default::default()
                }),
            )?;
            self.d2d.SetTarget(&alvo);
            self.d2d.SetDpi(dpi, dpi);
            let (w, h, dados) = capsula(self.k as f32);
            self.corpo = Some(self.d2d.CreateBitmap(
                D2D_SIZE_U { width: w, height: h },
                Some(dados.as_ptr().cast()),
                w * 4,
                &D2D1_BITMAP_PROPERTIES1 { pixelFormat: formato, dpiX: dpi, dpiY: dpi, ..Default::default() },
            )?);
        }
        Ok(())
    }

    /// Monta o nome do microfone (com reticências se não couber); só quando ele muda.
    pub fn microfone(&mut self, texto: &str) -> Result<()> {
        if self.nome.as_ref().is_some_and(|n| n.texto == texto) {
            return Ok(());
        }
        let cabe = (FITA_ESQ - MARGEM - 4.0) as f32;
        let mut visto = texto.to_string();
        let mut inteiro = self.escrita.texto(&visto, &self.escrita.nome)?;
        let mut corte = texto.to_string();
        while inteiro.largo > cabe && corte.pop().is_some() {
            visto = format!("{}…", corte.trim_end());
            inteiro = self.escrita.texto(&visto, &self.escrita.nome)?;
        }
        let mut letras = Vec::new();
        for (byte, letra) in visto.char_indices() {
            let antes = self.escrita.texto(&visto[..byte], &self.escrita.nome)?.largo;
            letras.push((antes, self.escrita.texto(&letra.to_string(), &self.escrita.nome)?));
        }
        self.nome = Some(Nome { texto: texto.to_string(), inteiro, letras });
        Ok(())
    }

    /// Opacidade da barra inteira, aplicada pelo compositor.
    pub fn opacidade(&mut self, valor: f32) -> Result<()> {
        if valor != self.opacidade {
            self.opacidade = valor;
            // SAFETY: objetos vivos desta thread.
            unsafe {
                self.grupo.SetOpacity2(valor)?;
                self.dcomp.Commit()?;
            }
        }
        Ok(())
    }

    fn escrever(&self, t: &Texto, x: f32, desce: f32, rgb: u32, alfa: f64) {
        let y = (ALTO_JANELA as f32 - t.alto) / 2.0 + desce;
        // SAFETY: pincel e layout vivos, dentro de BeginDraw.
        unsafe {
            self.pincel.SetColor(&cor(rgb, alfa));
            self.d2d.DrawTextLayout(D2D_POINT_2F { x, y }, &t.layout, &self.pincel, D2D1_DRAW_TEXT_OPTIONS_NONE);
        }
    }

    /// A cápsula em três fatias: a ponta esquerda, o meio esticado e a ponta direita.
    fn corpo(&self, esq: f32, larga: f32) {
        let Some(bmp) = &self.corpo else { return };
        let k = self.k as f32;
        // SAFETY: bitmap vivo, dentro de BeginDraw. Retângulos alinhados em pixels inteiros: sem emenda.
        unsafe {
            let tam = bmp.GetPixelSize();
            let (bw, bh) = (tam.width as f32, tam.height as f32);
            let meio = (tam.width / 2) as f32;
            let x0 = ((esq - SOMBRA as f32) * k).round();
            let x1 = ((esq + larga + SOMBRA as f32) * k).round();
            let fatias = [
                (x0, x0 + meio, 0.0, meio),
                (x0 + meio, x1 - (bw - meio - 1.0), meio, meio + 1.0),
                (x1 - (bw - meio - 1.0), x1, meio + 1.0, bw),
            ];
            self.d2d.SetAntialiasMode(D2D1_ANTIALIAS_MODE_ALIASED);
            for (de, ate, fde, fate) in fatias {
                let destino = D2D_RECT_F { left: de / k, top: 0.0, right: ate / k, bottom: bh / k };
                // a origem é em DIPs do bitmap
                let origem = D2D_RECT_F { left: fde / k, top: 0.0, right: fate / k, bottom: bh / k };
                self.d2d.DrawBitmap(bmp, Some(&destino), 1.0, D2D1_INTERPOLATION_MODE_NEAREST_NEIGHBOR, Some(&origem), None);
            }
            self.d2d.SetAntialiasMode(D2D1_ANTIALIAS_MODE_PER_PRIMITIVE);
        }
    }

    /// Monta um quadro e o apresenta. `t` conta do começo do estado, `agora` é o relógio do programa.
    #[allow(clippy::too_many_arguments)]
    pub fn quadro(
        &mut self,
        larga: f64,
        gravacao: &Gravacao,
        relogio: &Relogio,
        t: f64,
        agora: f64,
        calmo: bool,
        desce: f64,
    ) -> Result<()> {
        let meio = (ALTO_JANELA / 2.0) as f32;
        let esq = (LARGO_JANELA - larga) as f32 / 2.0; // x da ponta esquerda da barra na janela
        // SAFETY: tudo entre BeginDraw e EndDraw, na thread dona do contexto.
        unsafe {
            self.d2d.BeginDraw();
            self.d2d.Clear(None);
            self.d2d.SetTransform(&Matrix3x2 { M11: 1.0, M12: 0.0, M21: 0.0, M22: 1.0, M31: 0.0, M32: desce as f32 });
        }
        self.corpo(esq, larga as f32);

        // tempo, à direita; todo dígito ocupa a mesma largura
        let mut x = larga - MARGEM;
        for d in relogio.digitos.iter().rev() {
            let indice = |c: char| c.to_digit(10).map_or(10, |n| n as usize);
            let casa = if d.novo == ':' { self.digitos[10].largo } else { self.passo };
            x -= casa as f64;
            let p = if calmo { 1.0 } else { d.troca(agora) };
            for (letra, alfa, desce) in [(d.novo, p, (1.0 - p) * 13.0), (d.antes, 1.0 - p, -p * 13.0)] {
                if alfa > 0.0 {
                    let g = &self.digitos[indice(letra)];
                    self.escrever(g, esq + x as f32 + (casa - g.largo) / 2.0, desce as f32, TEXTO, alfa);
                }
            }
        }
        let (de, ate) = (FITA_ESQ, x - 12.0);

        // nome do microfone: entra letra por letra, depois é desenhado inteiro
        if let Some(n) = &self.nome {
            let x = esq + MARGEM as f32;
            if calmo || t > LETRA_S + n.letras.len() as f64 * ENTRE_LETRAS_S {
                self.escrever(&n.inteiro, x, 0.0, APAGADO, 1.0);
            } else {
                for (i, (antes, letra)) in n.letras.iter().enumerate() {
                    let p = curva((t - i as f64 * ENTRE_LETRAS_S) / LETRA_S);
                    if p > 0.0 {
                        self.escrever(letra, x + antes, ((1.0 - p) * 9.0) as f32, APAGADO, p);
                    }
                }
            }
        }

        for b in gravacao.correndo(t, de, ate, calmo) {
            if b.x <= 8.0 || b.x >= larga - 8.0 {
                continue;
            }
            let (bx, meia, raio) = (esq + b.x as f32, b.altura.max(BARRA) as f32 / 2.0, BARRA as f32 / 2.0);
            let y = meio + b.y as f32;
            let r = D2D1_ROUNDED_RECT {
                rect: D2D_RECT_F { left: bx - raio, top: y - meia, right: bx + raio, bottom: y + meia },
                radiusX: raio,
                radiusY: raio,
            };
            // SAFETY: dentro de BeginDraw.
            unsafe {
                self.pincel.SetColor(&cor(b.cor, b.alfa));
                self.d2d.FillRoundedRectangle(&r, &self.pincel);
            }
        }

        // SAFETY: fecha o quadro aberto acima e o entrega no próximo vsync.
        unsafe {
            self.d2d.EndDraw(None, None)?;
            let r: HRESULT = self.swap.Present(1, DXGI_PRESENT(0));
            r.ok()
        }
    }
}

/// Cápsula escura em degradê, com fio de 1 px (mais forte no alto) e sombra: a mesma conta por pixel de `barra/`,
/// numa largura mínima, porque o trecho reto é igual em todas as colunas.
fn capsula(k: f32) -> (u32, u32, Vec<u32>) {
    let w = ((ALTURA + 8.0 + 2.0 * SOMBRA) as f32 * k).round() as usize;
    let h = (ALTO_JANELA as f32 * k).round() as usize;
    let mut saida = vec![0u32; w * h];
    let r = ALTURA as f32 * k / 2.0;
    let meia = (ALTURA + 8.0) as f32 * k / 2.0 - r;
    let canal = |c: u32, d: u32| (c >> d & 255) as f32;
    for y in 0..h {
        let dy = y as f32 + 0.5 - h as f32 / 2.0;
        let desce = (dy / (ALTURA as f32 * k) + 0.5).clamp(0.0, 1.0);
        let luz = 0.22 * (1.0 - 0.73 * desce);
        for x in 0..w {
            let qx = ((w as f32 / 2.0 - x as f32 - 0.5).abs() - meia).max(0.0);
            let d = (qx * qx + dy * dy).sqrt() - r;
            let sombra = (qx * qx + (dy - 4.0 * k).powi(2)).sqrt() - r;
            let dentro = (0.5 - d).clamp(0.0, 1.0);
            let no_fio = (d + k.max(1.0) + 0.5).clamp(0.0, 1.0) * luz;
            let escuro = 0.38 * (0.5 - sombra / (14.0 * k)).clamp(0.0, 1.0).powi(2) * (1.0 - dentro);
            let mut pixel = (((dentro + escuro) * 255.0) as u32) << 24;
            for i in [0u32, 8, 16] {
                let fundo = canal(FUNDO_ALTO, i) + (canal(FUNDO_BAIXO, i) - canal(FUNDO_ALTO, i)) * desce;
                pixel |= (((fundo + (canal(FIO, i) - fundo) * no_fio) * dentro) as u32) << i;
            }
            saida[y * w + x] = pixel;
        }
    }
    (w as u32, h as u32, saida)
}

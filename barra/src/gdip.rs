//! O mínimo da GDI+ (já vem no Windows) para a barra: texto e traço com borda suave sobre um bitmap BGRA pré-multiplicado.
use std::collections::HashMap;
use std::ptr::null_mut;

use windows_sys::Win32::Graphics::GdiPlus::{
    GdipCloneStringFormat, GdipCreateBitmapFromScan0, GdipCreateFont, GdipCreatePen1, GdipCreateSolidFill, GdipDeleteBrush,
    GdipDeleteFont, GdipDeleteGraphics, GdipDeletePen, GdipDeleteStringFormat, GdipDisposeImage, GdipDrawArc, GdipDrawLine,
    GdipDrawString,
    GdipFlush, GdipGetFontCollectionFamilyList, GdipGetImageGraphicsContext, GdipMeasureString, GdipNewPrivateFontCollection,
    GdipPrivateAddMemoryFont, GdipResetClip, GdipSetClipRect, GdipSetPenColor, GdipSetPenLineCap197819, GdipSetPenWidth,
    GdipSetPixelOffsetMode, GdipSetSmoothingMode, GdipSetSolidFillColor, GdipSetStringFormatFlags, GdipSetTextRenderingHint,
    GdipStringFormatGetGenericTypographic, GdiplusStartup, GdiplusStartupInput, GpBitmap, GpFont, GpFontFamily, GpGraphics,
    GpPen, GpSolidFill, GpStringFormat, RectF,
};

const PARGB: i32 = 0xE200B;
const PIXEL: i32 = 2;
static MEDIA: &[u8] = include_bytes!("../fontes/manrope_medium.ttf");
static FORTE: &[u8] = include_bytes!("../fontes/manrope_semibold.ttf");

#[derive(Clone, Copy, PartialEq, Eq, Hash)]
pub enum Peso {
    Medio,
    Forte,
}

fn conferir(onde: &str, status: i32) {
    assert!(status == 0, "GDI+ devolveu {status} em {onde}");
}

/// A GDI+ ligada e a Manrope carregada da memória do próprio programa; uma vez por processo.
#[derive(Clone, Copy)]
pub struct Fontes([*mut GpFontFamily; 2]);

impl Fontes {
    pub fn carregar() -> Self {
        let inicio = GdiplusStartupInput {
            GdiplusVersion: 1,
            DebugEventCallback: 0,
            SuppressBackgroundThread: 0,
            SuppressExternalCodecs: 0,
        };
        let mut ficha = 0;
        // SAFETY: ponteiros para variáveis locais vivas durante a chamada.
        conferir("GdiplusStartup", unsafe { GdiplusStartup(&mut ficha, &inicio, null_mut()) });
        Fontes([familia(MEDIA), familia(FORTE)])
    }
}

fn familia(ttf: &'static [u8]) -> *mut GpFontFamily {
    let (mut colecao, mut familia, mut achadas) = (null_mut(), null_mut(), 0);
    // SAFETY: a fonte é estática, então vale enquanto a coleção (nunca liberada) existir.
    unsafe {
        conferir("coleção", GdipNewPrivateFontCollection(&mut colecao));
        conferir("fonte", GdipPrivateAddMemoryFont(colecao, ttf.as_ptr().cast(), ttf.len() as i32));
        conferir("família", GdipGetFontCollectionFamilyList(colecao, 1, &mut familia, &mut achadas));
    }
    assert!(achadas == 1, "a Manrope não carregou");
    familia
}

/// Desenha sobre a memória `bits` (BGRA pré-multiplicado, linha 0 no alto).
pub struct Tela {
    img: *mut GpBitmap,
    g: *mut GpGraphics,
    pincel: *mut GpSolidFill,
    caneta: *mut GpPen,
    formato: *mut GpStringFormat,
    familias: Fontes,
    fontes: HashMap<(Peso, u32), *mut GpFont>,
    medidas: HashMap<(String, Peso, u32), (f64, f64)>,
    pub forca: f64, // opacidade de tudo o que se escreve e risca
}

fn argb(rgb: u32, alfa: f64) -> u32 {
    ((255.0 * alfa.clamp(0.0, 1.0)).round() as u32) << 24 | rgb
}

impl Tela {
    /// # Safety
    /// `bits` aponta para `w * h * 4` bytes que vivem mais que a `Tela`.
    pub unsafe fn nova(bits: *mut u8, w: i32, h: i32, familias: Fontes) -> Self {
        let (mut img, mut g, mut pincel, mut caneta) = (null_mut(), null_mut(), null_mut(), null_mut());
        let (mut generico, mut formato) = (null_mut(), null_mut());
        conferir("bitmap", GdipCreateBitmapFromScan0(w, h, w * 4, PARGB, bits, &mut img));
        conferir("desenho", GdipGetImageGraphicsContext(img.cast(), &mut g));
        GdipSetSmoothingMode(g, 4);
        GdipSetPixelOffsetMode(g, 4);
        GdipSetTextRenderingHint(g, 4); // suave sem ClearType, que não funciona sobre transparência
        conferir("pincel", GdipCreateSolidFill(0, &mut pincel));
        conferir("caneta", GdipCreatePen1(0, 1.0, PIXEL, &mut caneta));
        GdipSetPenLineCap197819(caneta, 2, 2, 0); // pontas redondas
        conferir("formato", GdipStringFormatGetGenericTypographic(&mut generico));
        conferir("formato", GdipCloneStringFormat(generico, &mut formato));
        GdipSetStringFormatFlags(formato, 0x800 | 0x1000 | 0x4000); // conta espaço no fim, sem quebra nem corte
        Tela { img, g, pincel, caneta, formato, familias, fontes: HashMap::new(), medidas: HashMap::new(), forca: 1.0 }
    }

    /// Garante na memória tudo o que foi desenhado.
    pub fn terminar(&self) {
        // SAFETY: `g` é válido enquanto a Tela existe.
        unsafe { GdipFlush(self.g, 1) };
    }

    fn fonte(&mut self, peso: Peso, px: f64) -> *mut GpFont {
        let familia = self.familias.0[peso as usize];
        *self.fontes.entry((peso, (px * 100.0).round() as u32)).or_insert_with(|| {
            let mut fonte = null_mut();
            // SAFETY: a família vive até o fim do processo.
            conferir("tamanho da fonte", unsafe { GdipCreateFont(familia, px as f32, 0, PIXEL, &mut fonte) });
            fonte
        })
    }

    /// Largura e altura, em pixels.
    pub fn medir(&mut self, texto: &str, peso: Peso, px: f64) -> (f64, f64) {
        let chave = (texto.to_string(), peso, (px * 100.0).round() as u32);
        if let Some(m) = self.medidas.get(&chave) {
            return *m;
        }
        let fonte = self.fonte(peso, px);
        let largo: Vec<u16> = texto.encode_utf16().collect();
        let area = RectF { X: 0.0, Y: 0.0, Width: 9999.0, Height: 999.0 };
        let mut r = RectF { X: 0.0, Y: 0.0, Width: 0.0, Height: 0.0 };
        // SAFETY: todos os ponteiros vivem durante a chamada; o tamanho do texto vai junto.
        unsafe {
            GdipMeasureString(
                self.g,
                largo.as_ptr(),
                largo.len() as i32,
                fonte,
                &area,
                self.formato,
                &mut r,
                null_mut(),
                null_mut(),
            )
        };
        let medida = (r.Width as f64, r.Height as f64);
        if self.medidas.len() > 500 {
            self.medidas.clear(); // textos de erro variam; não cresce para sempre
        }
        self.medidas.insert(chave, medida);
        medida
    }

    /// O texto inteiro, ou cortado com reticências.
    pub fn caber(&mut self, texto: &str, peso: Peso, px: f64, largura: f64) -> String {
        if self.medir(texto, peso, px).0 <= largura {
            return texto.to_string();
        }
        let mut corte = texto.to_string();
        loop {
            let tentativa = format!("{}…", corte.trim_end());
            if corte.pop().is_none() || self.medir(&tentativa, peso, px).0 <= largura {
                return tentativa;
            }
        }
    }

    /// `x` é a esquerda e `meio` o centro da linha.
    #[allow(clippy::too_many_arguments)]
    pub fn texto(&mut self, texto: &str, x: f64, meio: f64, peso: Peso, px: f64, rgb: u32, alfa: f64) {
        let h = self.medir(texto, peso, px).1;
        let fonte = self.fonte(peso, px);
        let largo: Vec<u16> = texto.encode_utf16().collect();
        let area = RectF { X: x as f32, Y: (meio - h / 2.0) as f32, Width: 9999.0, Height: h as f32 + 4.0 };
        // SAFETY: como em `medir`.
        unsafe {
            GdipSetSolidFillColor(self.pincel, argb(rgb, alfa * self.forca));
            GdipDrawString(self.g, largo.as_ptr(), largo.len() as i32, fonte, &area, self.formato, self.pincel.cast());
        }
    }

    /// Daqui em diante só desenha entre as duas posições; None volta ao normal.
    pub fn recorte(&self, faixa: Option<(f64, f64)>) {
        // SAFETY: `g` é válido enquanto a Tela existe.
        unsafe {
            match faixa {
                // 0 = troca o recorte
                Some((de, ate)) => GdipSetClipRect(self.g, de as f32, 0.0, (ate - de).max(0.0) as f32, 9999.0, 0),
                None => GdipResetClip(self.g),
            };
        }
    }

    pub fn linha(&self, de: (f64, f64), ate: (f64, f64), grossura: f64, rgb: u32, alfa: f64) {
        // SAFETY: `caneta` e `g` são válidos enquanto a Tela existe.
        unsafe {
            GdipSetPenColor(self.caneta, argb(rgb, alfa * self.forca));
            GdipSetPenWidth(self.caneta, grossura as f32);
            GdipDrawLine(self.g, self.caneta, de.0 as f32, de.1 as f32, ate.0 as f32, ate.1 as f32);
        }
    }

    /// Meia-volta aberta para cima.
    pub fn arco(&self, centro: (f64, f64), raio: f64, grossura: f64, rgb: u32, alfa: f64) {
        let (x, y, lado) = ((centro.0 - raio) as f32, (centro.1 - raio) as f32, (2.0 * raio) as f32);
        // SAFETY: como em `linha`.
        unsafe {
            GdipSetPenColor(self.caneta, argb(rgb, alfa * self.forca));
            GdipSetPenWidth(self.caneta, grossura as f32);
            GdipDrawArc(self.g, self.caneta, x, y, lado, lado, 0.0, 180.0);
        }
    }
}

impl Drop for Tela {
    fn drop(&mut self) {
        // SAFETY: cada objeto foi criado por esta Tela e é liberado uma vez só.
        unsafe {
            for fonte in self.fontes.values() {
                GdipDeleteFont(*fonte);
            }
            GdipDeleteGraphics(self.g);
            GdipDisposeImage(self.img.cast());
            GdipDeleteBrush(self.pincel.cast());
            GdipDeletePen(self.caneta);
            GdipDeleteStringFormat(self.formato);
        }
    }
}

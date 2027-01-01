//! Protótipo da barra do ditado (estado "gravando") em GPUI, para comparar com outras tecnologias.
//! As contas do movimento e o protocolo são os mesmos arquivos da barra em GDI+ (`barra/src`); aqui só mudam a janela e o desenho.
//! Medidas em px a 96 dpi: a GPUI cuida da escala da tela, e o "tamanho" pedido multiplica tudo (`tam`).
#![windows_subsystem = "windows"]

#[allow(dead_code)]
#[path = "../../barra/src/contas.rs"]
mod contas;
#[allow(dead_code)]
#[path = "../../barra/src/pedido.rs"]
mod pedido;
mod win;

use std::borrow::Cow;
use std::io::{BufRead, Write};
use std::time::Instant;

use futures::StreamExt;
use gpui::*;

use contas::*;
use pedido::{Aviso, Estado, Pedido, ler};

const SOMBRA: f64 = 22.0; // em volta da cápsula
const FOLGA: f64 = 10.0; // a mais embaixo, para a entrada subindo
const JANELA_L: f64 = LARGURA + 2.0 * SOMBRA;
const JANELA_A: f64 = ALTURA + 2.0 * SOMBRA + FOLGA;
const DISTANCIA: f64 = 12.0; // da cápsula até a barra de tarefas
const ENTRADA_S: f64 = 0.22;
const SAIDA_S: f64 = 0.18;
const SEM_VOZ: &str = "Não ouço sua voz";

fn dizer(linha: &str) {
    let mut saida = std::io::stdout();
    let _ = writeln!(saida, "{linha}").and_then(|_| saida.flush());
}

struct Barra {
    hwnd: isize,
    inicio: Instant,
    ativa: bool, // na tela (inclusive sumindo); fora disso não desenha nada
    aviso: Aviso,
    tam: f64,
    calmo: bool, // "Efeitos de animação" desligado no Windows
    gravacao: Gravacao,
    relogio: Relogio,
    volume: f64,
    voz: Option<bool>,
    calada: Option<f64>,
    larga: f64,
    veloc: f64,
    anterior: f64,
    t0: f64,
    nascida: f64,
    saindo: Option<f64>,
    topo_em: f64,
    pronto: bool, // falta avisar o primeiro quadro do estado
    marca: Option<Instant>, // começo do quadro, no tique da tela
    ultimo: Option<Instant>,
    custos: Vec<f64>,
    intervalos: Vec<f64>,
}

impl Barra {
    fn nova(hwnd: isize) -> Self {
        Barra {
            hwnd,
            inicio: Instant::now(),
            ativa: false,
            aviso: Aviso::default(),
            tam: 1.0,
            calmo: false,
            gravacao: Gravacao::nova(cores("")),
            relogio: Relogio::default(),
            volume: 0.0,
            voz: None,
            calada: None,
            larga: 0.0,
            veloc: 0.0,
            anterior: 0.0,
            t0: 0.0,
            nascida: 0.0,
            saindo: None,
            topo_em: 0.0,
            pronto: false,
            marca: None,
            ultimo: None,
            custos: Vec::new(),
            intervalos: Vec::new(),
        }
    }

    fn agora(&self) -> f64 {
        self.inicio.elapsed().as_secs_f64()
    }

    fn mostrar(&mut self, aviso: Aviso) {
        let agora = self.agora();
        self.calmo = win::sem_animacao();
        self.tam = tamanho(&aviso.tamanho);
        self.gravacao = Gravacao::nova(cores(&aviso.cor));
        self.relogio = Relogio::default();
        (self.volume, self.voz, self.calada) = (0.0, None, None);
        if !self.ativa {
            (self.ativa, self.nascida, self.anterior, self.veloc) = (true, agora, agora, 0.0);
            self.larga = LARGURA * 0.8;
        }
        self.aviso = aviso;
        (self.t0, self.saindo, self.pronto) = (agora, None, true);
    }

    fn sumir(&mut self) {
        if self.ativa {
            let agora = self.agora();
            self.saindo.get_or_insert(agora);
        }
    }

    fn medida(&self) -> String {
        fn p99(v: &[f64]) -> Option<f64> {
            let mut v = v.to_vec();
            v.sort_by(f64::total_cmp);
            v.get(v.len() * 99 / 100).copied()
        }
        let num = |v: Option<f64>, casas: usize| v.map_or("?".into(), |v| format!("{v:.casas$}"));
        let n = self.custos.len();
        let medio = (n > 0).then(|| self.custos.iter().sum::<f64>() / n as f64);
        let total: f64 = self.intervalos.iter().sum();
        let fps = (total > 0.0).then(|| self.intervalos.len() as f64 * 1e3 / total);
        format!(
            "medida: {n} quadros, {} fps, custo médio {} ms, p99 {} ms, intervalo p99 {} ms",
            num(fps, 0),
            num(medio, 2),
            num(p99(&self.custos), 2),
            num(p99(&self.intervalos), 1)
        )
    }
}

impl Render for Barra {
    fn render(&mut self, window: &mut Window, cx: &mut Context<Self>) -> impl IntoElement {
        if !self.ativa {
            return div();
        }
        let comeco = self.marca.take().unwrap_or_else(Instant::now);
        let agora = self.agora();
        let chega = if self.calmo { 1.0 } else { curva((agora - self.nascida) / ENTRADA_S) };
        let fica = match self.saindo {
            None => 1.0,
            Some(_) if self.calmo => 0.0,
            Some(s) => 1.0 - (agora - s) / SAIDA_S,
        };
        let eu = cx.entity();
        if fica <= 0.0 {
            // apresenta um quadro vazio e só então esconde: a próxima aparição não pisca o quadro antigo
            (self.ativa, self.ultimo, self.pronto) = (false, None, false);
            let hwnd = self.hwnd;
            cx.defer(move |cx| cx.foreground_executor().spawn(async move { win::esconder(hwnd) }).detach());
            return div();
        }
        if let Some(antes) = self.ultimo.replace(comeco) {
            self.intervalos.push(comeco.duration_since(antes).as_secs_f64() * 1e3);
        }
        let dt = agora - self.anterior;
        self.anterior = agora;
        (self.larga, self.veloc) = if self.calmo { (LARGURA, 0.0) } else { mola(self.larga, self.veloc, LARGURA, dt) };
        let t = agora - self.t0;
        self.relogio.acertar(t, agora);
        self.gravacao.ouvir(nivel(std::mem::take(&mut self.volume) * 2500.0)); // o ditado manda rms / 2500
        self.gravacao.avancar(t);
        if self.voz == Some(false) {
            self.calada.get_or_insert(agora);
        } else {
            self.calada = None;
        }

        // o próximo quadro sai no próximo tique da tela (é o request_animation_frame, com a hora anotada)
        let proximo = eu.clone();
        window.on_next_frame(move |_, cx| {
            proximo.update(cx, |b, cx| {
                b.marca = Some(Instant::now());
                cx.notify();
            })
        });
        // roda depois que a GPUI montou, desenhou e apresentou este quadro
        let depois = eu.clone();
        cx.defer(move |cx| {
            let (hwnd, reafirmar) = depois.update(cx, |b, _| {
                b.custos.push(comeco.elapsed().as_secs_f64() * 1e3);
                if b.pronto && win::visivel(b.hwnd) {
                    b.pronto = false;
                    dizer("pronto");
                }
                let agora = b.agora();
                let reafirmar = agora - b.topo_em > 0.25;
                if reafirmar {
                    b.topo_em = agora;
                }
                (b.hwnd, reafirmar)
            });
            if reafirmar {
                // a barra de tarefas também é "sempre no topo"
                cx.foreground_executor().spawn(async move { win::no_topo(hwnd) }).detach();
            }
        });

        let sobe = (1.0 - chega) * FOLGA;
        div().size_full().opacity((chega * fica).clamp(0.0, 1.0) as f32).child(
            canvas(
                |_, _, _| (),
                move |_, _, window, cx| eu.update(cx, |b, cx| Pintor { b, sobe, window, cx }.barra(agora)),
            )
            .size_full(),
        )
    }
}

/// O desenho de um quadro. x conta da ponta esquerda da cápsula e y do meio dela, em px do desenho.
struct Pintor<'a> {
    b: &'a Barra,
    sobe: f64,
    window: &'a mut Window,
    cx: &'a mut App,
}

fn cor(hex: u32, alfa: f64) -> Rgba {
    let mut c = rgb(hex);
    c.a = alfa.clamp(0.0, 1.0) as f32;
    c
}

impl Pintor<'_> {
    fn ponto(&self, x: f64, y: f64) -> Point<Pixels> {
        let b = self.b;
        let desce = if b.aviso.topo { -self.sobe } else { self.sobe };
        let (cx, cy) = (JANELA_L / 2.0 + x - b.larga / 2.0, SOMBRA + ALTURA / 2.0 + desce + y);
        point(px((cx * b.tam) as f32), px((cy * b.tam) as f32))
    }

    fn px(&self, v: f64) -> Pixels {
        px((v * self.b.tam) as f32)
    }

    /// Cápsula escura em degradê, com fio de 1 px (mais forte no alto) e sombra.
    fn corpo(&mut self, fio: u32) {
        let (forca, some) = if fio == FIO { (0.22, 0.73) } else { (1.0, 0.6) };
        let fora = Bounds::from_corners(self.ponto(0.0, -ALTURA / 2.0), self.ponto(self.b.larga, ALTURA / 2.0));
        let raio = self.px(ALTURA / 2.0);
        let sombra = BoxShadow {
            color: cor(0, 0.25).into(),
            offset: point(px(0.), self.px(4.0)),
            blur_radius: self.px(9.0),
            spread_radius: px(0.),
            inset: false,
        };
        self.window.paint_drop_shadows(fora, Corners::all(raio), &[sombra]);
        let degrade = |alto: u32, baixo: u32| {
            linear_gradient(180., linear_color_stop(rgb(alto), 0.), linear_color_stop(rgb(baixo), 1.))
        };
        let capsula = |limites: Bounds<Pixels>, raio: Pixels, fundo: Background| {
            quad(limites, raio, fundo, px(0.), transparent_black(), BorderStyle::default())
        };
        let borda = mistura(FUNDO_ALTO, fio, forca);
        let embaixo = mistura(FUNDO_BAIXO, fio, forca * (1.0 - some));
        self.window.paint_quad(capsula(fora, raio, degrade(borda, embaixo)));
        let um = self.px(1.0).max(px(1.0));
        self.window.paint_quad(capsula(fora.dilate(-um), raio - um, degrade(FUNDO_ALTO, FUNDO_BAIXO)));
    }

    fn linha(&mut self, texto: &str, peso: FontWeight, corpo: f64, cor: Rgba) -> ShapedLine {
        let run = TextRun {
            len: texto.len(),
            font: Font { weight: peso, ..font("Manrope") },
            color: cor.into(),
            background_color: None,
            underline: None,
            strikethrough: None,
        };
        let corpo = self.px(corpo);
        self.window.text_system().shape_line(SharedString::from(texto.to_owned()), corpo, &[run], None)
    }

    fn medir(&mut self, texto: &str, peso: FontWeight, corpo: f64) -> f64 {
        f32::from(self.linha(texto, peso, corpo, cor(TEXTO, 1.0)).width()) as f64 / self.b.tam
    }

    /// `meio` é o centro vertical do texto em relação ao meio da cápsula.
    #[allow(clippy::too_many_arguments)]
    fn texto(&mut self, texto: &str, x: f64, meio: f64, peso: FontWeight, corpo: f64, rgb: u32, alfa: f64) {
        let linha = self.linha(texto, peso, corpo, cor(rgb, alfa));
        let onde = self.ponto(x, meio - corpo * 0.7);
        let alto = self.px(corpo * 1.4);
        let _ = linha.paint(onde, alto, TextAlign::Left, None, self.window, self.cx);
    }

    /// O texto entra letra por letra, de baixo para cima; depois é desenhado inteiro.
    fn subindo(&mut self, texto: &str, x: f64, corpo: f64, rgb: u32, t: f64) {
        let peso = FontWeight::MEDIUM;
        if self.b.calmo || t > LETRA_S + texto.chars().count() as f64 * ENTRE_LETRAS_S {
            return self.texto(texto, x, 0.0, peso, corpo, rgb, 1.0);
        }
        for (i, (byte, letra)) in texto.char_indices().enumerate() {
            let p = curva((t - i as f64 * ENTRE_LETRAS_S) / LETRA_S);
            if p > 0.0 {
                let antes = self.medir(&texto[..byte], peso, corpo);
                self.texto(&texto[byte..byte + letra.len_utf8()], x + antes, (1.0 - p) * 9.0, peso, corpo, rgb, p);
            }
        }
    }

    fn caber(&mut self, texto: &str, corpo: f64, largura: f64) -> String {
        if self.medir(texto, FontWeight::MEDIUM, corpo) <= largura {
            return texto.into();
        }
        let mut curto = texto.to_owned();
        while curto.pop().is_some() {
            let com = format!("{}…", curto.trim_end());
            if self.medir(&com, FontWeight::MEDIUM, corpo) <= largura {
                return com;
            }
        }
        String::new()
    }

    /// Escreve o tempo na direita e devolve o espaço que ele tomou.
    fn tempo(&mut self, agora: f64) -> f64 {
        let b = self.b;
        let forte = FontWeight::SEMIBOLD;
        // largura igual para todo dígito: não treme
        let passo = (0..10).map(|d| self.medir(&d.to_string(), forte, 15.0)).fold(0.0, f64::max);
        let pontos = self.medir(":", forte, 15.0);
        let mut x = b.larga - MARGEM;
        for d in b.relogio.digitos.iter().rev() {
            let casa = if d.novo == ':' { pontos } else { passo };
            x -= casa;
            let p = if b.calmo { 1.0 } else { d.troca(agora) };
            for (letra, alfa, desce) in [(d.novo, p, (1.0 - p) * 13.0), (d.antes, 1.0 - p, -p * 13.0)] {
                if alfa > 0.0 {
                    let letra = letra.to_string();
                    let largo = self.medir(&letra, forte, 15.0);
                    self.texto(&letra, x + (casa - largo) / 2.0, desce, forte, 15.0, TEXTO, alfa);
                }
            }
        }
        b.larga - x
    }

    /// Traço vertical de pontas redondas como caminho vetorial: o paint_quad arredonda para o pixel e o movimento engasgaria.
    fn traco(&mut self, t: &Traco) {
        if t.x <= 8.0 || t.x >= self.b.larga - 8.0 {
            return;
        }
        let r = BARRA / 2.0;
        let meia = (t.altura - BARRA).max(0.0) / 2.0;
        let raios = point(self.px(r), self.px(r));
        let mut caminho = PathBuilder::fill();
        caminho.move_to(self.ponto(t.x - r, t.y - meia));
        caminho.arc_to(raios, px(0.), false, true, self.ponto(t.x + r, t.y - meia));
        caminho.line_to(self.ponto(t.x + r, t.y + meia));
        caminho.arc_to(raios, px(0.), false, true, self.ponto(t.x - r, t.y + meia));
        caminho.close();
        if let Ok(caminho) = caminho.build() {
            self.window.paint_path(caminho, cor(t.cor, t.alfa));
        }
    }

    fn barra(mut self, agora: f64) {
        let b = self.b;
        let t = agora - b.t0;
        self.corpo(if b.voz == Some(false) { AVISO } else { FIO });
        let dir = b.larga - self.tempo(agora) - 12.0;
        let nome = self.caber(&b.aviso.microfone, 13.0, FITA_ESQ - MARGEM - 4.0);
        self.subindo(&nome, MARGEM, 13.0, APAGADO, t);
        if let Some(desde) = b.calada {
            let largo = self.medir(SEM_VOZ, FontWeight::MEDIUM, 13.0);
            self.subindo(SEM_VOZ, (FITA_ESQ + dir - largo) / 2.0, 13.0, AVISO, agora - desde);
        } else {
            for traco in b.gravacao.correndo(t, FITA_ESQ, dir, b.calmo) {
                self.traco(&traco);
            }
        }
    }
}

/// Lê os pedidos numa thread; o fim da entrada fecha o canal.
fn escutar() -> futures::channel::mpsc::UnboundedReceiver<Pedido> {
    let (envia, recebe) = futures::channel::mpsc::unbounded();
    std::thread::spawn(move || {
        let mut entrada = std::io::stdin().lock();
        let mut linha = Vec::new();
        while entrada.read_until(b'\n', &mut linha).is_ok_and(|n| n > 0) {
            if let Some(p) = ler(&String::from_utf8_lossy(&linha)) {
                if envia.unbounded_send(p).is_err() {
                    break;
                }
            }
            linha.clear();
        }
    });
    recebe
}

fn main() {
    win::ligar_dpi();
    gpui_platform::application().run(|cx: &mut App| {
        let fontes: [&[u8]; 2] = [
            include_bytes!("../../barra/fontes/manrope_medium.ttf"),
            include_bytes!("../../barra/fontes/manrope_semibold.ttf"),
        ];
        cx.text_system().add_fonts(fontes.map(Cow::Borrowed).to_vec()).expect("a Manrope não carregou");
        if !cx.text_system().all_font_names().iter().any(|n| n == "Manrope") {
            eprintln!("aviso: a família Manrope não apareceu na GPUI");
        }
        cx.set_text_rendering_mode(TextRenderingMode::Grayscale); // janela transparente não tem ClearType
        let opcoes = WindowOptions {
            window_bounds: Some(WindowBounds::Windowed(Bounds::new(
                point(px(0.), px(0.)),
                size(px(JANELA_L as f32), px(JANELA_A as f32)),
            ))),
            titlebar: None,
            focus: false,
            show: false,
            kind: WindowKind::PopUp,
            is_movable: false,
            is_resizable: false,
            is_minimizable: false,
            window_background: WindowBackgroundAppearance::Transparent,
            // sem isto a GPUI limita a 30 quadros/s a janela sem foco, e esta nunca o recebe
            inactive_frame_interval: None,
            low_power_frame_interval: None,
            thermal_frame_interval: None,
            ..Default::default()
        };
        let abrindo = cx.open_window(opcoes, |window, cx| {
            let hwnd = win::hwnd(window);
            cx.new(|_| Barra::nova(hwnd))
        });
        let mut pedidos = escutar();
        cx.spawn(async move |cx| {
            let janela = abrindo.await.expect("a janela da barra não abriu");
            let hwnd = janela.update(cx, |b, _, _| b.hwnd).expect("sem janela");
            // o Win32 fica fora dos `update`: ele chama a janela de volta na hora
            win::preparar(hwnd);
            while let Some(pedido) = pedidos.next().await {
                match pedido {
                    Pedido::Mostrar(aviso) if aviso.estado == Estado::Gravando => {
                        let (tam, topo) = (tamanho(&aviso.tamanho), aviso.topo);
                        let _ = janela.update(cx, |b, _, _| b.mostrar(aviso));
                        win::mostrar(hwnd, JANELA_L * tam, JANELA_A * tam, (DISTANCIA - SOMBRA) * tam, FOLGA * tam, topo);
                        let _ = janela.update(cx, |_, _, cx| cx.notify());
                    }
                    // o protótipo só tem o "gravando": os outros estados escondem
                    Pedido::Mostrar(_) | Pedido::Sumir => drop(janela.update(cx, |b, _, cx| {
                        b.sumir();
                        cx.notify();
                    })),
                    Pedido::Volume(v) => drop(janela.update(cx, |b, _, _| b.volume = b.volume.max(v))),
                    Pedido::Voz(v) => drop(janela.update(cx, |b, _, _| b.voz = Some(v))),
                }
            }
            if let Ok(medida) = janela.update(cx, |b, _, _| b.medida()) {
                dizer(&medida);
            }
            std::process::exit(0);
        })
        .detach();
    });
}

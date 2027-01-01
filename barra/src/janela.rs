//! A janela da barra: em camadas (transparência por pixel), sempre por cima e sem nunca receber o foco. Só aceita clique no
//! "Não ouvi sua voz", por causa do botão Reanalisar, e mesmo ali o campo em uso continua ativo para receber o texto.
//!
//! Escondida, fica parada esperando mensagem: não gasta processador.
use std::io::{BufRead, Write};
use std::ptr::{null, null_mut};
use std::sync::atomic::{AtomicBool, Ordering::Relaxed};
use std::time::{Duration, Instant};

use windows_sys::Win32::Foundation::{HWND, LPARAM, LRESULT, POINT, SIZE, WPARAM};
use windows_sys::Win32::Graphics::Dwm::DwmFlush;
use windows_sys::Win32::Graphics::Gdi::{GetMonitorInfoW, MonitorFromWindow, BLENDFUNCTION, MONITORINFO};
use windows_sys::Win32::System::LibraryLoader::GetModuleHandleW;
use windows_sys::Win32::UI::HiDpi::{
    GetDpiForMonitor, SetProcessDpiAwarenessContext, DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2,
};
use windows_sys::Win32::UI::WindowsAndMessaging::*;

use crate::contas::{cores, curva, mola, tamanho, ALTURA};
use crate::desenho::{Cena, Desenho, SOMBRA};
use crate::gdip::Fontes;
use crate::pedido::{ler, Aviso, Estado, Pedido};

const DISTANCIA: f64 = 12.0; // da barra até a borda da tela (ou a barra de tarefas)
const ENTRADA_S: f64 = 0.22;
const SAIDA_S: f64 = 0.18;
const SOBE: f64 = 10.0; // aparece subindo 10 px
const PEDIDO: u32 = WM_APP;
const FIM: u32 = WM_APP + 1;

static NO_BOTAO: AtomicBool = AtomicBool::new(false); // para o cursor de mão

/// Quanto cada estado fica na tela antes de a barra sumir; os outros esperam o próximo estado.
fn prazo(aviso: &Aviso) -> f64 {
    match aviso.estado {
        Estado::Colado => 1.5,
        Estado::Erro => 3.5,
        Estado::NaoOuvi if aviso.botao => 8.0,
        Estado::NaoOuvi => 4.0,
        _ => f64::INFINITY,
    }
}

unsafe extern "system" fn mensagem(h: HWND, m: u32, w: WPARAM, l: LPARAM) -> LRESULT {
    match m {
        WM_MOUSEACTIVATE => MA_NOACTIVATE as LRESULT, // o clique no botão não tira o foco do campo
        WM_SETCURSOR => {
            SetCursor(LoadCursorW(null_mut(), if NO_BOTAO.load(Relaxed) { IDC_HAND } else { IDC_ARROW }));
            1
        }
        _ => DefWindowProcW(h, m, w, l),
    }
}

struct Janela {
    hwnd: HWND,
    fontes: Fontes,
    desenho: Option<Desenho>, // refeito quando muda a escala da tela ou o tamanho da barra
    cena: Cena,
    inicio: Instant,
    x: i32,
    y: i32,
    visivel: bool,
    t0: f64,
    nascida: f64,
    saindo: Option<f64>,
    anterior: f64,
    para: f64,
    veloc: f64,
    topo_em: f64,
    quadros: Option<Vec<(f64, f64)>>, // com --medir: custo do quadro e intervalo desde o anterior, em ms
}

pub fn rodar(medir: bool) {
    let classe: Vec<u16> = "RenanTalkBarra\0".encode_utf16().collect();
    // SAFETY: chamadas Win32 com ponteiros vivos; a janela pertence a esta thread até o fim.
    let hwnd = unsafe {
        SetProcessDpiAwarenessContext(DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2);
        let inst = GetModuleHandleW(null());
        let mut wc: WNDCLASSW = std::mem::zeroed();
        wc.lpfnWndProc = Some(mensagem);
        wc.hInstance = inst;
        wc.lpszClassName = classe.as_ptr();
        RegisterClassW(&wc);
        let ex = WS_EX_LAYERED | WS_EX_TRANSPARENT | WS_EX_TOPMOST | WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE;
        CreateWindowExW(ex, classe.as_ptr(), null(), WS_POPUP, 0, 0, 1, 1, null_mut(), null_mut(), inst, null())
    };
    assert!(!hwnd.is_null(), "a janela da barra não abriu");
    escutar(hwnd as isize);
    let mut j = Janela {
        hwnd,
        fontes: Fontes::carregar(),
        desenho: None,
        cena: Cena::nova(),
        inicio: Instant::now(),
        x: 0,
        y: 0,
        visivel: false,
        t0: 0.0,
        nascida: 0.0,
        saindo: None,
        anterior: 0.0,
        para: 0.0,
        veloc: 0.0,
        topo_em: 0.0,
        quadros: medir.then(Vec::new),
    };
    j.laco();
    j.contar();
}

/// Lê os pedidos numa thread e os entrega na fila da janela. O ditado fechou (ou caiu): a entrada acaba e a barra sai.
fn escutar(hwnd: isize) {
    std::thread::spawn(move || {
        let mut entrada = std::io::stdin().lock();
        let mut linha = Vec::new();
        while entrada.read_until(b'\n', &mut linha).is_ok_and(|n| n > 0) {
            if let Some(p) = ler(&String::from_utf8_lossy(&linha)) {
                let p = Box::into_raw(Box::new(p));
                // SAFETY: a Box vira ponteiro aqui e volta a ser Box em `tratar`; se a fila recusar, volta já.
                unsafe {
                    if PostMessageW(hwnd as HWND, PEDIDO, 0, p as LPARAM) == 0 {
                        drop(Box::from_raw(p));
                    }
                }
            }
            linha.clear();
        }
        // SAFETY: só um aviso para a fila.
        unsafe { PostMessageW(hwnd as HWND, FIM, 0, 0) };
    });
}

impl Janela {
    fn agora(&self) -> f64 {
        self.inicio.elapsed().as_secs_f64()
    }

    fn estado(&self) -> Estado {
        self.cena.aviso.estado
    }

    fn laco(&mut self) {
        // SAFETY: MSG é só dados, e as chamadas recebem ponteiros locais.
        unsafe {
            let mut m: MSG = std::mem::zeroed();
            loop {
                if self.estado() == Estado::Parada {
                    if std::mem::take(&mut self.visivel) {
                        ShowWindow(self.hwnd, SW_HIDE);
                    }
                    if GetMessageW(&mut m, null_mut(), 0, 0) <= 0 || !self.tratar(&m) {
                        return;
                    }
                }
                while PeekMessageW(&mut m, null_mut(), 0, 0, PM_REMOVE) != 0 {
                    if !self.tratar(&m) {
                        return;
                    }
                }
                if self.estado() == Estado::Parada {
                    continue;
                }
                let antes = self.agora();
                self.quadro(antes);
                let custo = self.agora() - antes;
                if self.assentada(antes) {
                    MsgWaitForMultipleObjects(0, null(), 0, 50, QS_ALLINPUT); // nada se mexe: o ponteiro acorda antes
                    continue;
                }
                // uma vez por atualização da tela; sem composição (tela apagada, sessão remota) o DwmFlush volta na hora
                if DwmFlush() < 0 || self.agora() - antes < 0.003 {
                    std::thread::sleep(Duration::from_millis(10));
                }
                let intervalo = self.agora() - antes;
                if let Some(q) = &mut self.quadros {
                    q.push((custo * 1e3, intervalo * 1e3));
                }
            }
        }
    }

    /// A animação do estado acabou e ele só espera o prazo ou o clique.
    fn assentada(&self, agora: f64) -> bool {
        prazo(&self.cena.aviso).is_finite()
            && agora - self.t0 > 1.2
            && self.saindo.is_none()
            && (self.cena.larga - self.para).abs() < 0.05
    }

    /// Devolve false quando é hora de sair.
    unsafe fn tratar(&mut self, m: &MSG) -> bool {
        match m.message {
            WM_QUIT | FIM => return false,
            PEDIDO => self.receber(*Box::from_raw(m.lParam as *mut Pedido)),
            WM_LBUTTONDOWN => self.cena.apertado = self.no_botao(),
            WM_LBUTTONUP => {
                let clicou = std::mem::take(&mut self.cena.apertado) && self.no_botao();
                if clicou && self.saindo.is_none() {
                    self.clicavel(false); // um clique só
                    let mut saida = std::io::stdout();
                    let _ = saida.write_all(b"reanalisar\n").and_then(|_| saida.flush());
                }
            }
            _ => {
                TranslateMessage(m);
                DispatchMessageW(m);
            }
        }
        true
    }

    fn no_botao(&self) -> bool {
        let Some(d) = self.desenho.as_ref().filter(|_| self.cena.aviso.botao) else { return false };
        let mut p = POINT { x: 0, y: 0 };
        // SAFETY: ponteiro local.
        unsafe { GetCursorPos(&mut p) };
        let (x, y) = ((p.x - self.x) as f64, (p.y - self.y) as f64);
        let [x0, y0, x1, y1] = d.area_botao;
        (x0..x1).contains(&x) && (y0..y1).contains(&y)
    }

    /// Fora do "Não ouvi" o clique atravessa a barra.
    fn clicavel(&mut self, sim: bool) {
        self.cena.aviso.botao &= sim;
        // SAFETY: a janela é desta thread.
        unsafe {
            let atual = GetWindowLongPtrW(self.hwnd, GWL_EXSTYLE);
            let atravessa = WS_EX_TRANSPARENT as isize;
            SetWindowLongPtrW(self.hwnd, GWL_EXSTYLE, if sim { atual & !atravessa } else { atual | atravessa });
        }
    }

    fn receber(&mut self, pedido: Pedido) {
        let agora = self.agora();
        match pedido {
            Pedido::Volume(v) => self.cena.volume = self.cena.volume.max(v),
            Pedido::Voz(ouviu) => self.cena.voz = Some(ouviu),
            Pedido::Sumir => {
                self.saindo.get_or_insert(agora); // some com o que estava mostrando
            }
            Pedido::Mostrar(aviso) => self.mostrar(aviso, agora),
        }
    }

    fn mostrar(&mut self, mut aviso: Aviso, agora: f64) {
        let aparecendo = self.estado() == Estado::Parada;
        let gravando = aviso.estado == Estado::Gravando;
        if gravando || aparecendo {
            self.cena.calmo = sem_animacao();
            self.cena.cores = cores(&aviso.cor);
            self.cena.recomecar(); // reanálise: não há gravação nova para mostrar
            self.posicionar(&aviso);
        } else {
            aviso.ingles = self.cena.aviso.ingles; // o inglês é do ditado inteiro
            aviso.topo = self.cena.aviso.topo;
        }
        let Some(desenho) = &mut self.desenho else { return };
        self.para = desenho.largura(&aviso);
        if aparecendo {
            (self.nascida, self.anterior, self.veloc) = (agora, agora, 0.0);
            self.cena.larga = self.para * 0.8;
        }
        let botao = aviso.botao;
        self.cena.aviso = aviso;
        self.cena.apertado = false;
        (self.t0, self.saindo) = (agora, None);
        self.clicavel(botao);
    }

    /// Embaixo (ou no alto) do monitor da janela em uso.
    fn posicionar(&mut self, aviso: &Aviso) {
        // SAFETY: MONITORINFO é só dados, com o tamanho preenchido; ponteiros locais.
        let (area, escala) = unsafe {
            let monitor = MonitorFromWindow(GetForegroundWindow(), 2); // o mais próximo
            let mut mi: MONITORINFO = std::mem::zeroed();
            mi.cbSize = std::mem::size_of::<MONITORINFO>() as u32;
            GetMonitorInfoW(monitor, &mut mi);
            let (mut dx, mut dy) = (96, 96);
            GetDpiForMonitor(monitor, 0, &mut dx, &mut dy);
            (mi.rcWork, dx as f64 / 96.0)
        };
        let k = escala * tamanho(&aviso.tamanho);
        if self.desenho.as_ref().is_none_or(|d| d.k != k) {
            self.desenho = Some(Desenho::novo(k, self.fontes));
        }
        let Some(d) = &self.desenho else { return };
        self.x = (area.left + area.right - d.w) / 2;
        let fora = ((DISTANCIA - SOMBRA) * k).round() as i32;
        self.y = if aviso.topo { area.top + fora } else { area.bottom - d.h - fora };
    }

    fn quadro(&mut self, agora: f64) {
        let dt = agora - self.anterior;
        self.anterior = agora;
        self.cena.sobre = self.no_botao();
        self.cena.apertado &= self.cena.sobre;
        NO_BOTAO.store(self.cena.sobre, Relaxed);
        if self.cena.sobre {
            self.t0 += dt; // com o ponteiro no botão, espera o clique
        } else if agora - self.t0 > prazo(&self.cena.aviso) {
            self.saindo.get_or_insert(agora);
        }
        let calmo = self.cena.calmo;
        let chega = if calmo { 1.0 } else { curva((agora - self.nascida) / ENTRADA_S) };
        let fica = self.saindo.map_or(1.0, |s| if calmo { 0.0 } else { 1.0 - (agora - s) / SAIDA_S });
        if fica <= 0.0 {
            self.clicavel(false);
            self.cena.aviso = Aviso::default();
            return;
        }
        (self.cena.larga, self.veloc) = if calmo { (self.para, 0.0) } else { mola(self.cena.larga, self.veloc, self.para, dt) };
        let t = agora - self.t0;
        let Some(d) = &mut self.desenho else { return };
        d.quadro(&mut self.cena, t, agora);
        let sobe = ((1.0 - chega) * SOBE * d.k).round() as i32;
        let onde = POINT { x: self.x, y: self.y + if self.cena.aviso.topo { -sobe } else { sobe } };
        let mistura = BLENDFUNCTION {
            BlendOp: 0,
            BlendFlags: 0,
            SourceConstantAlpha: (255.0 * (chega * fica).clamp(0.0, 1.0)).round() as u8,
            AlphaFormat: 1,
        };
        // SAFETY: ponteiros locais; `dc` tem o bitmap de w x h selecionado.
        unsafe {
            UpdateLayeredWindow(
                self.hwnd,
                null_mut(),
                &onde,
                &SIZE { cx: d.w, cy: d.h },
                d.dc,
                &POINT { x: 0, y: 0 },
                0,
                &mistura,
                ULW_ALPHA,
            );
            // a barra de tarefas também é "sempre no topo": reafirma; aparece só depois do primeiro quadro pronto
            let primeiro = !self.visivel;
            if !self.visivel || agora - self.topo_em > 0.25 {
                (self.visivel, self.topo_em) = (true, agora);
                SetWindowPos(self.hwnd, HWND_TOPMOST, 0, 0, 0, 0, SWP_NOACTIVATE | SWP_NOMOVE | SWP_NOSIZE | SWP_SHOWWINDOW);
            }
            if primeiro && self.quadros.is_some() {
                println!("pronto"); // só na comparação de tecnologias
            }
        }
    }

    /// Com --medir, escreve na saída o custo e o ritmo dos quadros.
    fn contar(&mut self) {
        let Some(mut q) = self.quadros.take().filter(|q| !q.is_empty()) else { return };
        let (n, p99) = (q.len(), q.len() * 99 / 100);
        let total: f64 = q.iter().map(|x| x.1).sum();
        let medio = q.iter().map(|x| x.0).sum::<f64>() / n as f64;
        q.sort_by(|a, b| a.0.total_cmp(&b.0));
        let custo = q[p99].0;
        q.sort_by(|a, b| a.1.total_cmp(&b.1));
        println!(
            "medida: {n} quadros, {:.0} fps, custo médio {medio:.2} ms, p99 {custo:.2} ms, intervalo p99 {:.1} ms",
            n as f64 * 1e3 / total,
            q[p99].1
        );
    }
}

/// "Efeitos de animação" desligado no Windows.
fn sem_animacao() -> bool {
    let mut liga = 1i32;
    // SAFETY: o Windows escreve um BOOL no ponteiro local.
    unsafe { SystemParametersInfoW(SPI_GETCLIENTAREAANIMATION, 0, (&mut liga as *mut i32).cast(), 0) };
    liga == 0
}

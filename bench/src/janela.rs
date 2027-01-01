//! Janela, pedidos pela entrada padrão e ritmo: um quadro cada vez que a swapchain libera (waitable object).
//! Escondida, fica parada esperando mensagem.
use std::io::{BufRead, Write};
use std::time::Instant;

use windows::core::{w, Result, PCWSTR};
use windows::Win32::Foundation::{COLORREF, HWND, LPARAM, LRESULT, POINT, RECT, WAIT_OBJECT_0, WAIT_TIMEOUT, WPARAM};
use windows::Win32::Graphics::Gdi::{GetMonitorInfoW, MonitorFromPoint, MONITORINFO, MONITOR_DEFAULTTOPRIMARY};
use windows::Win32::System::LibraryLoader::GetModuleHandleW;
use windows::Win32::UI::HiDpi::{
    GetDpiForMonitor, SetProcessDpiAwarenessContext, DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2, MDT_EFFECTIVE_DPI,
};
use windows::Win32::UI::WindowsAndMessaging::*;

use crate::contas::{cores, curva, mola, nivel, tamanho, Gravacao, Relogio, LARGURA};
use crate::grafico::{Grafico, SOMBRA};
use crate::pedido::{ler, Aviso, Estado, Pedido};

const DISTANCIA: f64 = 12.0;
const ENTRADA_S: f64 = 0.22;
const SAIDA_S: f64 = 0.18;
const SOBE: f64 = 10.0;
const PEDIDO: u32 = WM_APP;
const FIM: u32 = WM_APP + 1;

fn dizer(linha: &str) {
    let mut saida = std::io::stdout();
    let _ = writeln!(saida, "{linha}").and_then(|_| saida.flush());
}

unsafe extern "system" fn mensagem(h: HWND, m: u32, w: WPARAM, l: LPARAM) -> LRESULT {
    match m {
        WM_NCHITTEST => LRESULT(HTTRANSPARENT as isize),
        WM_MOUSEACTIVATE => LRESULT(MA_NOACTIVATE as isize),
        _ => DefWindowProcW(h, m, w, l),
    }
}

/// Área útil e escala do monitor principal.
fn monitor() -> (RECT, f64) {
    // SAFETY: ponteiros locais, com o tamanho preenchido.
    unsafe {
        let m = MonitorFromPoint(POINT::default(), MONITOR_DEFAULTTOPRIMARY);
        let mut mi = MONITORINFO { cbSize: std::mem::size_of::<MONITORINFO>() as u32, ..Default::default() };
        let _ = GetMonitorInfoW(m, &mut mi);
        let (mut dx, mut dy) = (96, 96);
        let _ = GetDpiForMonitor(m, MDT_EFFECTIVE_DPI, &mut dx, &mut dy);
        (mi.rcWork, dx as f64 / 96.0)
    }
}

/// "Efeitos de animação" desligado no Windows.
fn sem_animacao() -> bool {
    let mut liga = 1i32;
    // SAFETY: o Windows escreve um BOOL no ponteiro local.
    let _ = unsafe {
        SystemParametersInfoW(SPI_GETCLIENTAREAANIMATION, 0, Some((&mut liga as *mut i32).cast()), Default::default())
    };
    liga == 0
}

fn criar_janela() -> Result<HWND> {
    // SAFETY: classe e textos estáticos; a janela é desta thread.
    unsafe {
        let _ = SetProcessDpiAwarenessContext(DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2);
        let inst = GetModuleHandleW(None)?;
        let classe = w!("BarraDcomp");
        let wc = WNDCLASSW { lpfnWndProc: Some(mensagem), hInstance: inst.into(), lpszClassName: classe, ..Default::default() };
        RegisterClassW(&wc);
        let ex = WS_EX_NOREDIRECTIONBITMAP
            | WS_EX_LAYERED
            | WS_EX_TRANSPARENT
            | WS_EX_TOPMOST
            | WS_EX_TOOLWINDOW
            | WS_EX_NOACTIVATE;
        let hwnd = CreateWindowExW(ex, classe, PCWSTR::null(), WS_POPUP, 0, 0, 1, 1, None, None, inst, None)?;
        // janela em camadas só aparece depois disto
        SetLayeredWindowAttributes(hwnd, COLORREF(0), 255, LWA_ALPHA)?;
        Ok(hwnd)
    }
}

/// Lê os pedidos numa thread e os entrega na fila da janela. Fim da entrada: avisa para sair.
fn escutar(hwnd: isize) {
    std::thread::spawn(move || {
        let hwnd = HWND(hwnd as *mut _);
        let mut entrada = std::io::stdin().lock();
        let mut linha = Vec::new();
        while entrada.read_until(b'\n', &mut linha).is_ok_and(|n| n > 0) {
            if let Some(p) = ler(&String::from_utf8_lossy(&linha)) {
                let p = Box::into_raw(Box::new(p));
                // SAFETY: a Box volta a ser Box em `tratar`; se a fila recusar, volta já.
                unsafe {
                    if PostMessageW(hwnd, PEDIDO, WPARAM(0), LPARAM(p as isize)).is_err() {
                        drop(Box::from_raw(p));
                    }
                }
            }
            linha.clear();
        }
        // SAFETY: só um aviso para a fila.
        let _ = unsafe { PostMessageW(hwnd, FIM, WPARAM(0), LPARAM(0)) };
    });
}

struct Janela {
    hwnd: HWND,
    grafico: Grafico,
    inicio: Instant,
    gravacao: Gravacao,
    relogio: Relogio,
    volume: f64,
    calmo: bool,
    topo: bool,
    ativa: bool, // há o que mostrar
    visivel: bool,
    pronto: bool, // falta avisar o primeiro quadro deste estado
    t0: f64,
    nascida: f64,
    saindo: Option<f64>,
    anterior: f64,
    larga: f64,
    veloc: f64,
    topo_em: f64,
    ultimo: Option<f64>, // começo do quadro anterior, enquanto visível
    custos: Vec<f64>,
    intervalos: Vec<f64>,
}

pub fn rodar() -> Result<()> {
    let hwnd = criar_janela()?;
    let mut j = Janela {
        hwnd,
        grafico: Grafico::novo(hwnd, monitor().1)?,
        inicio: Instant::now(),
        gravacao: Gravacao::nova(cores("")),
        relogio: Relogio::default(),
        volume: 0.0,
        calmo: false,
        topo: false,
        ativa: false,
        visivel: false,
        pronto: false,
        t0: 0.0,
        nascida: 0.0,
        saindo: None,
        anterior: 0.0,
        larga: LARGURA,
        veloc: 0.0,
        topo_em: 0.0,
        ultimo: None,
        custos: Vec::with_capacity(1 << 16),
        intervalos: Vec::with_capacity(1 << 16),
    };
    escutar(hwnd.0 as isize);
    j.laco()?;
    j.contar();
    Ok(())
}

impl Janela {
    fn agora(&self) -> f64 {
        self.inicio.elapsed().as_secs_f64()
    }

    fn laco(&mut self) -> Result<()> {
        let mut m = MSG::default();
        loop {
            // SAFETY: MSG local; o handle da swapchain vive enquanto o Grafico existir.
            unsafe {
                if !self.ativa {
                    if std::mem::take(&mut self.visivel) {
                        let _ = ShowWindow(self.hwnd, SW_HIDE);
                    }
                    self.ultimo = None;
                    if GetMessageW(&mut m, None, 0, 0).0 <= 0 || !self.tratar(&m)? {
                        return Ok(());
                    }
                }
                while PeekMessageW(&mut m, None, 0, 0, PM_REMOVE).as_bool() {
                    if !self.tratar(&m)? {
                        return Ok(());
                    }
                }
                if !self.ativa {
                    continue;
                }
                let r = MsgWaitForMultipleObjectsEx(Some(&[self.grafico.vez]), 100, QS_ALLINPUT, MWMO_INPUTAVAILABLE);
                // a vez da swapchain (ou ela não respondeu em 100 ms); senão chegou mensagem
                if r == WAIT_OBJECT_0 || r == WAIT_TIMEOUT {
                    self.quadro()?;
                }
            }
        }
    }

    /// Devolve false quando é hora de sair.
    unsafe fn tratar(&mut self, m: &MSG) -> Result<bool> {
        match m.message {
            WM_QUIT | FIM => return Ok(false),
            PEDIDO => match *Box::from_raw(m.lParam.0 as *mut Pedido) {
                Pedido::Volume(v) => self.volume = self.volume.max(v),
                Pedido::Sumir => {
                    let agora = self.agora();
                    self.saindo.get_or_insert(agora);
                }
                Pedido::Mostrar(aviso) if aviso.estado == Estado::Gravando => self.mostrar(aviso)?,
                _ => {}
            },
            _ => {
                let _ = TranslateMessage(m);
                DispatchMessageW(m);
            }
        }
        Ok(true)
    }

    fn mostrar(&mut self, aviso: Aviso) -> Result<()> {
        let agora = self.agora();
        self.calmo = sem_animacao();
        self.topo = aviso.topo;
        self.gravacao = Gravacao::nova(cores(&aviso.cor));
        self.relogio = Relogio::default();
        self.volume = 0.0;
        let (area, escala) = monitor();
        let k = escala * tamanho(&aviso.tamanho);
        self.grafico.escala(k)?;
        self.grafico.microfone(&aviso.microfone)?;
        let (w, h) = self.grafico.tamanho();
        let x = (area.left + area.right - w) / 2;
        let fora = ((DISTANCIA - SOMBRA) * k).round() as i32;
        let y = if self.topo { area.top + fora } else { area.bottom - h - fora };
        if !self.ativa {
            (self.nascida, self.anterior, self.veloc, self.larga) = (agora, agora, 0.0, LARGURA * 0.8);
        }
        (self.ativa, self.pronto, self.t0, self.saindo) = (true, true, agora, None);
        // SAFETY: janela desta thread.
        unsafe { SetWindowPos(self.hwnd, HWND_TOPMOST, x, y, w, h, SWP_NOACTIVATE) }
    }

    fn quadro(&mut self) -> Result<()> {
        let agora = self.agora();
        let dt = agora - self.anterior;
        self.anterior = agora;
        let calmo = self.calmo;
        let chega = if calmo { 1.0 } else { curva((agora - self.nascida) / ENTRADA_S) };
        let fica = self.saindo.map_or(1.0, |s| if calmo { 0.0 } else { 1.0 - (agora - s) / SAIDA_S });
        if fica <= 0.0 {
            self.ativa = false;
            return Ok(());
        }
        (self.larga, self.veloc) = if calmo { (LARGURA, 0.0) } else { mola(self.larga, self.veloc, LARGURA, dt) };
        let t = agora - self.t0;
        self.relogio.acertar(t, agora);
        self.gravacao.ouvir(nivel(std::mem::take(&mut self.volume) * 2500.0));
        self.gravacao.avancar(t);
        let sobe = (1.0 - chega) * SOBE;
        let desce = if self.topo { -sobe } else { sobe };
        self.grafico.opacidade((chega * fica).clamp(0.0, 1.0) as f32)?;
        self.grafico.quadro(self.larga, &self.gravacao, &self.relogio, t, agora, calmo, desce)?;
        self.custos.push((self.agora() - agora) * 1e3);
        if let Some(antes) = self.ultimo.replace(agora) {
            self.intervalos.push((agora - antes) * 1e3);
        }
        // a barra de tarefas também é "sempre no topo": reafirma; aparece só depois do primeiro quadro pronto
        if !self.visivel || agora - self.topo_em > 0.25 {
            (self.visivel, self.topo_em) = (true, agora);
            let flags = SWP_NOACTIVATE | SWP_NOMOVE | SWP_NOSIZE | SWP_SHOWWINDOW;
            // SAFETY: janela desta thread.
            unsafe { SetWindowPos(self.hwnd, HWND_TOPMOST, 0, 0, 0, 0, flags)? };
        }
        if std::mem::take(&mut self.pronto) {
            dizer("pronto");
        }
        Ok(())
    }

    fn contar(&mut self) {
        let p99 = |v: &mut Vec<f64>| {
            v.sort_by(f64::total_cmp);
            v.get(v.len() * 99 / 100).map_or("?".to_string(), |x| format!("{x:.2}"))
        };
        let n = self.custos.len();
        let media = if n == 0 { "?".into() } else { format!("{:.2}", self.custos.iter().sum::<f64>() / n as f64) };
        let total: f64 = self.intervalos.iter().sum();
        let fps = if total > 0.0 { format!("{:.0}", self.intervalos.len() as f64 * 1e3 / total) } else { "?".into() };
        let (custo, intervalo) = (p99(&mut self.custos), p99(&mut self.intervalos));
        dizer(&format!(
            "medida: {n} quadros, {fps} fps, custo médio {media} ms, p99 {custo} ms, intervalo p99 {intervalo} ms"
        ));
    }
}

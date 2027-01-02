//! A janela da barra: em camadas (transparência por pixel), sempre por cima e sem nunca receber o foco. Só aceita clique nos
//! estados com botão (`Estado::acoes`), e mesmo ali o campo em uso continua ativo para receber o texto.
//!
//! Escondida, fica parada esperando mensagem: não gasta processador.
use std::io::{BufRead, Write};
use std::ptr::{null, null_mut};
use std::sync::atomic::{AtomicBool, Ordering::Relaxed};
use std::time::{Duration, Instant};

use windows_sys::w;
use windows_sys::Win32::Foundation::{HWND, LPARAM, LRESULT, POINT, SIZE, WPARAM};
use windows_sys::Win32::Graphics::Dwm::DwmFlush;
use windows_sys::Win32::Graphics::Gdi::{GetMonitorInfoW, MonitorFromWindow, BLENDFUNCTION, MONITORINFO};
use windows_sys::Win32::System::LibraryLoader::GetModuleHandleW;
use windows_sys::Win32::System::Registry::{RegGetValueW, HKEY_CURRENT_USER, RRF_RT_REG_DWORD};
use windows_sys::Win32::UI::HiDpi::{
    GetDpiForMonitor, SetProcessDpiAwarenessContext, DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2,
};
use windows_sys::Win32::UI::WindowsAndMessaging::*;

use crate::contas::{curva, entre, mola, tamanho, tema, voar, voo, ALTURA, LARGURA_MAX};
use crate::desenho::{alvo, Cena, Desenho, SOMBRA};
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
        Estado::NaoOuvi | Estado::SemCampo if aviso.botao => 8.0,
        Estado::NaoOuvi | Estado::SemCampo | Estado::Recado => 4.0,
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
    pausa: f64, // tempo com o ponteiro no botão: adia o prazo sem parar a animação
    nascida: f64,
    saindo: Option<f64>,
    indo: bool, // a caminho do ícone na bandeja
    icone: (i32, i32), // interrompida, a barra volta pelo mesmo caminho
    anterior: f64,
    para: f64,
    veloc: f64,
    topo_em: f64,
}

pub fn rodar() {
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
        pausa: 0.0,
        nascida: 0.0,
        saindo: None,
        indo: false,
        icone: (0, 0),
        anterior: 0.0,
        para: 0.0,
        veloc: 0.0,
        topo_em: 0.0,
    };
    j.laco();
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
                if self.assentada(antes) {
                    MsgWaitForMultipleObjects(0, null(), 0, 50, QS_ALLINPUT); // nada se mexe: o ponteiro acorda antes
                    continue;
                }
                // uma vez por atualização da tela; sem composição (tela apagada, sessão remota) o DwmFlush volta na hora
                if DwmFlush() < 0 || self.agora() - antes < 0.003 {
                    std::thread::sleep(Duration::from_millis(10));
                }
            }
        }
    }

    /// A animação do estado acabou e ele só espera o prazo ou o clique.
    fn assentada(&self, agora: f64) -> bool {
        !matches!(self.estado(), Estado::Gravando | Estado::Escrevendo)
            && agora - self.t0 > 1.2
            && self.saindo.is_none()
            && !self.indo
            && self.cena.voo == 0.0
            && (self.cena.larga - self.para).abs() < 0.05
    }

    /// Devolve false quando é hora de sair.
    unsafe fn tratar(&mut self, m: &MSG) -> bool {
        match m.message {
            WM_QUIT | FIM => return false,
            PEDIDO => self.receber(*Box::from_raw(m.lParam as *mut Pedido)),
            WM_LBUTTONDOWN => self.cena.apertado = self.no_botao(),
            WM_LBUTTONUP => {
                // vale o botão em que o clique começou e terminou
                let clicado = self.cena.apertado.take().filter(|b| self.no_botao() == Some(*b));
                if let (Some(i), None) = (clicado, self.saindo) {
                    let pedido = self.estado().acoes()[i].saida();
                    self.cena.escolhido = Some(i);
                    self.clicavel(false); // um clique só
                    self.pausa = self.agora() - self.t0; // o prazo recomeça: a barra espera a resposta do ditado
                    let mut saida = std::io::stdout();
                    let _ = saida.write_all(pedido.as_bytes()).and_then(|_| saida.flush());
                }
            }
            _ => {
                TranslateMessage(m);
                DispatchMessageW(m);
            }
        }
        true
    }

    fn no_botao(&self) -> Option<usize> {
        let d = self.desenho.as_ref().filter(|_| self.cena.aviso.botao)?;
        let mut p = POINT { x: 0, y: 0 };
        // SAFETY: ponteiro local.
        unsafe { GetCursorPos(&mut p) };
        alvo(&d.botoes, (p.x - self.x) as f64, (p.y - self.y) as f64)
    }

    /// Sem botão o clique atravessa a barra.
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
            Pedido::Ir(..) if self.estado() == Estado::Parada => {} // escondida: nada a levar
            Pedido::Ir(..) if self.cena.calmo => {
                self.saindo.get_or_insert(agora);
            }
            Pedido::Ir(x, y) => {
                (self.indo, self.icone) = (true, (x, y));
                self.anterior = agora; // parada, a barra quase não desenha: o caminho começa neste quadro
                self.clicavel(false);
            }
            Pedido::Mostrar(aviso) => self.mostrar(aviso, agora),
        }
    }

    fn mostrar(&mut self, mut aviso: Aviso, agora: f64) {
        let aparecendo = self.estado() == Estado::Parada;
        let gravando = aviso.estado == Estado::Gravando;
        if gravando || aparecendo {
            self.cena.calmo = sem_animacao();
            self.cena.recomecar(tema(&aviso.cor, tema_claro())); // reanálise: não há gravação nova para mostrar
            self.posicionar(&aviso);
        } else {
            aviso.topo = self.cena.aviso.topo;
        }
        let Some(desenho) = &mut self.desenho else { return };
        self.para = desenho.largura(&aviso);
        desenho.botoes.clear(); // o clique não pode cair no botão do aviso anterior
        if aparecendo {
            (self.nascida, self.anterior, self.veloc) = (agora, agora, 0.0);
            self.cena.larga = self.para * 0.8;
        }
        let botao = aviso.botao;
        self.cena.sem_faixa = self.estado() != Estado::Escrevendo;
        self.cena.aviso = aviso;
        (self.cena.apertado, self.cena.escolhido) = (None, None);
        (self.t0, self.pausa, self.saindo, self.indo) = (agora, 0.0, None, false);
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
        let atual = self.desenho.take().filter(|d| d.k == k);
        let d = self.desenho.insert(atual.unwrap_or_else(|| Desenho::novo(k, self.fontes)));
        d.maximo = ((area.right - area.left) as f64 / k - 2.0 * DISTANCIA).clamp(ALTURA, LARGURA_MAX);
        self.x = (area.left + area.right - d.w) / 2;
        let fora = ((DISTANCIA - SOMBRA) * k).round() as i32;
        self.y = if aviso.topo { area.top + fora } else { area.bottom - d.h - fora };
    }

    fn quadro(&mut self, agora: f64) {
        let dt = agora - self.anterior;
        self.anterior = agora;
        self.cena.sobre = self.no_botao();
        self.cena.apertado = self.cena.apertado.filter(|b| self.cena.sobre == Some(*b));
        NO_BOTAO.store(self.cena.sobre.is_some(), Relaxed);
        self.cena.voo = if self.cena.calmo { 0.0 } else { voar(self.cena.voo, self.indo, dt) };
        if self.cena.sobre.is_some() {
            self.pausa += dt; // com o ponteiro no botão, espera o clique
        } else if agora - self.t0 - self.pausa > prazo(&self.cena.aviso) {
            self.saindo.get_or_insert(agora);
        }
        let calmo = self.cena.calmo;
        let chega = if calmo { 1.0 } else { curva((agora - self.nascida) / ENTRADA_S) };
        let fica = self.saindo.map_or(1.0, |s| if calmo { 0.0 } else { 1.0 - (agora - s) / SAIDA_S });
        if fica <= 0.0 || self.cena.voo >= 1.0 {
            self.clicavel(false);
            (self.cena.voo, self.indo) = (0.0, false);
            self.cena.aviso = Aviso::default();
            return;
        }
        (self.cena.larga, self.veloc) = if calmo { (self.para, 0.0) } else { mola(self.cena.larga, self.veloc, self.para, dt) };
        let t = agora - self.t0;
        let Some(d) = &mut self.desenho else { return };
        d.quadro(&mut self.cena, t, agora);
        let sobe = ((1.0 - chega) * SOBE * d.k).round() as i32;
        let v = voo(self.cena.voo, self.cena.larga);
        let caminho = |de: i32, lado: i32, ate: i32| entre(de as f64, (ate - lado / 2) as f64, v.anda).round() as i32;
        let onde = POINT {
            x: caminho(self.x, d.w, self.icone.0),
            y: caminho(self.y + if self.cena.aviso.topo { -sobe } else { sobe }, d.h, self.icone.1),
        };
        let mistura = BLENDFUNCTION {
            BlendOp: 0,
            BlendFlags: 0,
            SourceConstantAlpha: (255.0 * (chega * fica * v.alfa).clamp(0.0, 1.0)).round() as u8,
            AlphaFormat: 1,
        };
        // SAFETY: ponteiros locais; `dc` tem o bitmap de w x h selecionado.
        unsafe {
            UpdateLayeredWindow(
                self.hwnd,
                null_mut(),
                &onde,
                &SIZE { cx: d.w, cy: d.h },
                d.dc(),
                &POINT { x: 0, y: 0 },
                0,
                &mistura,
                ULW_ALPHA,
            );
            // a barra de tarefas também é "sempre no topo": reafirma; aparece só depois do primeiro quadro pronto
            if !self.visivel || agora - self.topo_em > 0.25 {
                (self.visivel, self.topo_em) = (true, agora);
                SetWindowPos(self.hwnd, HWND_TOPMOST, 0, 0, 0, 0, SWP_NOACTIVATE | SWP_NOMOVE | SWP_NOSIZE | SWP_SHOWWINDOW);
            }
        }
    }
}

/// Aplicativos no modo claro, em Personalização › Cores. Sem o valor, escuro.
fn tema_claro() -> bool {
    let (mut claro, mut tamanho) = (0u32, 4u32);
    // SAFETY: o Windows escreve no máximo um DWORD no ponteiro local; os textos são constantes terminadas em zero.
    unsafe {
        RegGetValueW(
            HKEY_CURRENT_USER,
            w!("Software\\Microsoft\\Windows\\CurrentVersion\\Themes\\Personalize"),
            w!("AppsUseLightTheme"),
            RRF_RT_REG_DWORD,
            null_mut(),
            (&mut claro as *mut u32).cast(),
            &mut tamanho,
        )
    };
    claro == 1
}

/// "Efeitos de animação" desligado no Windows.
fn sem_animacao() -> bool {
    let mut liga = 1i32;
    // SAFETY: o Windows escreve um BOOL no ponteiro local.
    unsafe { SystemParametersInfoW(SPI_GETCLIENTAREAANIMATION, 0, (&mut liga as *mut i32).cast(), 0) };
    liga == 0
}

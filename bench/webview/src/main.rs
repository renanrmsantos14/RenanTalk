//! Protótipo da barra do ditado em WebView2: a janela e o stdin ficam aqui, a cena em ui/index.html.
#![cfg_attr(windows, windows_subsystem = "windows")]

use std::io::{BufRead, Write};
use std::sync::atomic::{AtomicBool, Ordering::SeqCst};
use std::time::Duration;

use tauri::{AppHandle, Manager, WebviewUrl, WebviewWindow, WebviewWindowBuilder};
use windows_sys::Win32::Foundation::HWND;
use windows_sys::Win32::UI::WindowsAndMessaging::*;

const LARGURA: f64 = 514.0; // LARGURA_MAX + sombra dos dois lados, como a barra de referência
const ALTURA: f64 = 90.0;
const SOMBRA: f64 = 22.0;
const DISTANCIA: f64 = 12.0;

static LENDO: AtomicBool = AtomicBool::new(false);

fn dizer(linha: &str) {
    let mut saida = std::io::stdout().lock();
    let _ = writeln!(saida, "{linha}").and_then(|_| saida.flush());
}

/// O HWND da janela. As mudanças de estilo e de visibilidade vão direto pelo Win32: o show() do tao recalcula os
/// estilos e apagaria os que ele não conhece.
fn hwnd(janela: &WebviewWindow) -> HWND {
    janela.hwnd().expect("janela sem HWND").0 as HWND
}

/// Mostra sem ativar, embaixo (ou no alto) no centro do monitor principal. `tamanho` é o ajuste de espessura.
#[tauri::command]
fn mostrar(janela: WebviewWindow, tamanho: f64, topo: bool) {
    let Ok(Some(monitor)) = janela.primary_monitor() else { return };
    let k = monitor.scale_factor() * tamanho;
    let area = monitor.work_area();
    let (w, h) = ((LARGURA * k).round() as i32, (ALTURA * k).round() as i32);
    let x = area.position.x + (area.size.width as i32 - w) / 2;
    let fora = ((DISTANCIA - SOMBRA) * k).round() as i32;
    let y = if topo { area.position.y + fora } else { area.position.y + area.size.height as i32 - h - fora };
    // SAFETY: a janela vive enquanto o programa roda.
    unsafe { SetWindowPos(hwnd(&janela), HWND_TOPMOST, x, y, w, h, SWP_NOACTIVATE | SWP_SHOWWINDOW) };
}

#[tauri::command]
fn esconder(janela: WebviewWindow) {
    // SAFETY: idem.
    unsafe { ShowWindow(hwnd(&janela), SW_HIDE) };
}

/// A barra de tarefas também é "sempre no topo": reafirma.
#[tauri::command]
fn no_topo(janela: WebviewWindow) {
    // SAFETY: idem.
    unsafe { SetWindowPos(hwnd(&janela), HWND_TOPMOST, 0, 0, 0, 0, SWP_NOACTIVATE | SWP_NOMOVE | SWP_NOSIZE) };
}

#[tauri::command]
fn pronto() {
    dizer("pronto");
}

#[tauri::command]
fn medida(app: AppHandle, linha: String) {
    dizer(&linha);
    app.exit(0);
}

/// A página carregou (fontes inclusive): começa a ler os pedidos.
#[tauri::command]
fn pagina_pronta(janela: WebviewWindow) {
    if LENDO.swap(true, SeqCst) {
        return;
    }
    std::thread::spawn(move || {
        let mut entrada = std::io::stdin().lock();
        let mut linha = Vec::new();
        while entrada.read_until(b'\n', &mut linha).is_ok_and(|n| n > 0) {
            let texto = serde_json::to_string(&String::from_utf8_lossy(&linha)).expect("texto vira JSON");
            let _ = janela.eval(&format!("pedido({texto})"));
            linha.clear();
        }
        let _ = janela.eval("fim()");
        // a página não respondeu: sai assim mesmo, sem inventar número
        std::thread::sleep(Duration::from_secs(3));
        dizer("medida: ? quadros, ? fps, custo médio ? ms, p99 ? ms, intervalo p99 ? ms");
        janela.app_handle().exit(0);
    });
}

fn main() {
    tauri::Builder::default()
        .invoke_handler(tauri::generate_handler![mostrar, esconder, no_topo, pronto, medida, pagina_pronta])
        .setup(|app| {
            let janela = WebviewWindowBuilder::new(app, "barra", WebviewUrl::App("index.html".into()))
                .title("RenanTalk barra (bench)")
                .inner_size(LARGURA, ALTURA)
                .decorations(false)
                .transparent(true)
                .shadow(false)
                .resizable(false)
                .always_on_top(true)
                .skip_taskbar(true)
                .focused(false)
                .visible(false)
                .data_directory(std::env::temp_dir().join("renantalk-bench-webview2"))
                .build()?;
            janela.set_ignore_cursor_events(true)?;
            let h = hwnd(&janela);
            // SAFETY: a janela acabou de ser criada nesta thread.
            unsafe {
                let extra = (WS_EX_NOACTIVATE | WS_EX_TRANSPARENT | WS_EX_TOOLWINDOW | WS_EX_LAYERED) as isize;
                let estilo = GetWindowLongPtrW(h, GWL_EXSTYLE) & !(WS_EX_APPWINDOW as isize);
                SetWindowLongPtrW(h, GWL_EXSTYLE, estilo | extra);
                SetLayeredWindowAttributes(h, 0, 255, LWA_ALPHA); // em camadas sem isto, a janela não aparece
            }
            Ok(())
        })
        .run(tauri::generate_context!())
        .expect("o Tauri não abriu");
}

//! O que a GPUI não oferece para esta barra, feito direto no HWND: não receber foco, o clique atravessar,
//! mostrar sem ativar, esconder e posicionar.
use std::ptr::null_mut;

use gpui::Window;
use raw_window_handle::{HasWindowHandle, RawWindowHandle};
use windows_sys::Win32::Foundation::{HWND, POINT};
use windows_sys::Win32::Graphics::Gdi::{GetMonitorInfoW, MONITOR_DEFAULTTOPRIMARY, MONITORINFO, MonitorFromPoint};
use windows_sys::Win32::UI::HiDpi::{
    DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2, GetDpiForMonitor, SetProcessDpiAwarenessContext,
};
use windows_sys::Win32::UI::WindowsAndMessaging::*;

pub fn ligar_dpi() {
    // SAFETY: chamada sem ponteiros; se o manifesto da GPUI já definiu, só falha sem efeito.
    unsafe { SetProcessDpiAwarenessContext(DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2) };
}

pub fn hwnd(window: &Window) -> isize {
    match HasWindowHandle::window_handle(window).map(|h| h.as_raw()) {
        Ok(RawWindowHandle::Win32(h)) => h.hwnd.get(),
        _ => panic!("sem HWND"),
    }
}

// SAFETY (todas abaixo): o HWND é da janela da GPUI, que vive até o processo sair, e as chamadas saem da thread dela.

pub fn preparar(h: isize) {
    let h = h as HWND;
    unsafe {
        SetWindowLongPtrW(h, GWL_STYLE, WS_POPUP as isize); // o PopUp da GPUI nasce com estilo 0, que ganha legenda
        let ex = GetWindowLongPtrW(h, GWL_EXSTYLE);
        let mais = WS_EX_NOACTIVATE | WS_EX_TRANSPARENT | WS_EX_LAYERED;
        SetWindowLongPtrW(h, GWL_EXSTYLE, ex | mais as isize);
        SetLayeredWindowAttributes(h, 0, 255, LWA_ALPHA); // sem isto a janela em camadas não aparece
        SetWindowPos(h, null_mut(), 0, 0, 0, 0, SWP_FRAMECHANGED | SWP_NOMOVE | SWP_NOSIZE | SWP_NOZORDER | SWP_NOACTIVATE);
    }
}

/// Embaixo (ou no alto) e no centro do monitor principal. Medidas em px a 96 dpi, já com o "tamanho".
pub fn mostrar(h: isize, largura: f64, altura: f64, fora: f64, folga: f64, topo: bool) {
    unsafe {
        let monitor = MonitorFromPoint(POINT { x: 0, y: 0 }, MONITOR_DEFAULTTOPRIMARY);
        let mut mi: MONITORINFO = std::mem::zeroed();
        mi.cbSize = std::mem::size_of::<MONITORINFO>() as u32;
        GetMonitorInfoW(monitor, &mut mi);
        let (mut dx, mut dy) = (96, 96);
        GetDpiForMonitor(monitor, 0, &mut dx, &mut dy);
        let k = dx as f64 / 96.0;
        let px = |v: f64| (v * k).round() as i32;
        let (w, alto, area) = (px(largura), px(altura), mi.rcWork);
        let y = if topo { area.top + px(fora) } else { area.bottom - px(altura - folga) - px(fora) };
        let x = (area.left + area.right - w) / 2;
        SetWindowPos(h as HWND, HWND_TOPMOST, x, y, w, alto, SWP_NOACTIVATE | SWP_SHOWWINDOW);
    }
}

pub fn esconder(h: isize) {
    unsafe { ShowWindow(h as HWND, SW_HIDE) };
}

pub fn no_topo(h: isize) {
    unsafe { SetWindowPos(h as HWND, HWND_TOPMOST, 0, 0, 0, 0, SWP_NOACTIVATE | SWP_NOMOVE | SWP_NOSIZE) };
}

pub fn visivel(h: isize) -> bool {
    unsafe { IsWindowVisible(h as HWND) != 0 }
}

/// "Efeitos de animação" desligado no Windows.
pub fn sem_animacao() -> bool {
    let mut liga = 1i32;
    unsafe { SystemParametersInfoW(SPI_GETCLIENTAREAANIMATION, 0, (&mut liga as *mut i32).cast(), 0) };
    liga == 0
}

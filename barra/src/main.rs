//! Barra do ditado do RenanTalk no Windows. O ditado (app/luz.py) abre este programa e manda os avisos pela entrada padrão
//! (formato em pedido.rs); a animação roda aqui, sem depender do Python. Responde "reanalisar" na saída padrão.
#![cfg_attr(windows, windows_subsystem = "windows")]
#![cfg_attr(not(windows), allow(dead_code))]

mod contas;
#[cfg(windows)]
mod desenho;
#[cfg(windows)]
mod gdip;
#[cfg(windows)]
mod janela;
mod pedido;

fn main() {
    #[cfg(windows)]
    janela::rodar(std::env::args().any(|a| a == "--medir"));
}

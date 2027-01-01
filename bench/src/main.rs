//! Protótipo da barra do ditado na GPU (D3D11 + Direct2D + DirectWrite + DirectComposition), só o estado "gravando".
//! Medidas, animação e protocolo são os mesmos arquivos de `barra/`, incluídos sem alteração.
#![windows_subsystem = "windows"]

#[allow(dead_code)]
#[path = "../../barra/src/contas.rs"]
mod contas;
mod grafico;
mod janela;
#[allow(dead_code)]
#[path = "../../barra/src/pedido.rs"]
mod pedido;

fn main() {
    if let Err(e) = janela::rodar() {
        eprintln!("erro: {e}");
        std::process::exit(1);
    }
}

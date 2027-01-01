fn main() {
    // as fontes são as mesmas da barra de referência; entram na tela embutida antes de o Tauri a empacotar
    for fonte in ["manrope_medium.ttf", "manrope_semibold.ttf"] {
        let de = format!("../../barra/fontes/{fonte}");
        println!("cargo:rerun-if-changed={de}");
        std::fs::copy(de, format!("ui/{fonte}")).expect("fonte Manrope");
    }
    tauri_build::build()
}

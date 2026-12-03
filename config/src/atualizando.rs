//! Popup animado enquanto o RenanTalk se atualiza (ou se instala).
//!
//! Uso: renantalk-config --atualizando <versão> [<arquivo_sinal>] [--instalar]
//! Quem aplica a atualização (app/atualizador.py, ou o instalador) escreve as fases no stdin, uma
//! por linha em JSON: {"fase": "baixando", "fracao": 0.42}. Fases: baixando, instalando,
//! dependencias, reiniciando, erro. Quando o stdin fecha, espera o ditado novo criar o arquivo de
//! sinal e some; desiste em 2 min (e em 10 min no total). Um clique fecha o popup a qualquer momento.
//! A tela é `app/ui/atualizando.html`; ela pergunta o estado a cada ~120 ms (`estado_popup`).

use serde_json::{json, Value};
use std::io::BufRead;
use std::path::PathBuf;
use std::sync::Mutex;
use std::time::{Duration, Instant};
use tauri::{WebviewUrl, WebviewWindowBuilder};

pub const ARG: &str = "--atualizando";
const DESISTE: Duration = Duration::from_secs(120); // espera pelo ditado novo depois que o stdin fecha
const LIMITE_TOTAL: Duration = Duration::from_secs(600); // pip na instalação pode demorar; nunca fica além disso
const ESPERA_PRONTO: Duration = Duration::from_millis(1600); // tempo da animação de "pronto" antes de sair
const ESPERA_ERRO: Duration = Duration::from_millis(3200);

static ESTADO: Mutex<Option<Value>> = Mutex::new(None);

fn estado() -> Value {
    ESTADO.lock().unwrap().clone().unwrap_or_else(|| json!({ "fase": "procurando", "fracao": null }))
}

fn definir(v: Value) {
    *ESTADO.lock().unwrap() = Some(v);
}

/// Aplica uma linha do stdin ao estado. Linha inválida ou fase desconhecida não muda nada.
pub fn aplicar(atual: &Value, linha: &str) -> Option<Value> {
    const FASES: &[&str] = &["baixando", "instalando", "dependencias", "reiniciando", "erro"];
    if atual["fase"] == "erro" {
        return None; // erro é final
    }
    let v: Value = serde_json::from_str(linha.trim()).ok()?;
    let fase = v["fase"].as_str().filter(|f| FASES.contains(f))?;
    let fracao = v["fracao"].as_f64().map(|f| f.clamp(0.0, 1.0));
    Some(json!({ "fase": fase, "fracao": fracao }))
}

#[tauri::command]
fn estado_popup() -> Value {
    estado()
}

#[tauri::command]
fn fechar_popup(app: tauri::AppHandle) {
    app.exit(0);
}

fn acompanhar(app: tauri::AppHandle, sinal: Option<PathBuf>) {
    for linha in std::io::stdin().lock().lines() {
        let Ok(linha) = linha else { break };
        if let Some(novo) = aplicar(&estado(), &linha) {
            definir(novo);
        }
    }
    // stdin fechou: quem atualizava terminou
    if estado()["fase"] == "erro" {
        std::thread::sleep(ESPERA_ERRO);
        app.exit(0);
        return;
    }
    definir(json!({ "fase": "abrindo", "fracao": null }));
    let inicio = Instant::now();
    if let Some(sinal) = sinal {
        while inicio.elapsed() < DESISTE && !sinal.exists() {
            std::thread::sleep(Duration::from_millis(250));
        }
        let _ = std::fs::remove_file(&sinal);
    }
    definir(json!({ "fase": "pronto", "fracao": 1.0 }));
    std::thread::sleep(ESPERA_PRONTO);
    app.exit(0);
}

pub fn rodar(args: &[String], contexto: tauri::Context) {
    let versao = args.first().cloned().unwrap_or_default();
    let sinal = args.get(1).filter(|a| !a.starts_with("--")).map(PathBuf::from);
    let modo = if args.iter().any(|a| a == "--instalar") { "instalar" } else { "atualizar" };
    let dados = json!({ "versao": versao, "modo": modo });
    tauri::Builder::default()
        .invoke_handler(tauri::generate_handler![estado_popup, fechar_popup])
        .setup(move |app| {
            WebviewWindowBuilder::new(app, "atualizando", WebviewUrl::App("atualizando.html".into()))
                .title("RenanTalk")
                .inner_size(440.0, 236.0)
                .resizable(false)
                .decorations(false)
                .transparent(true)
                .shadow(false)
                .always_on_top(true)
                .skip_taskbar(true)
                .focused(false) // não rouba o foco de quem está digitando
                .center()
                .initialization_script(&format!("window.POPUP = {dados};"))
                .build()?;
            let h = app.handle().clone();
            std::thread::spawn(move || acompanhar(h, sinal));
            let h = app.handle().clone();
            std::thread::spawn(move || {
                std::thread::sleep(LIMITE_TOTAL);
                h.exit(0); // rede de segurança: nunca fica preso na tela
            });
            Ok(())
        })
        .run(contexto)
        .expect("erro ao abrir o popup de atualização");
}

#[cfg(test)]
mod testes {
    use super::*;

    #[test]
    fn fases_validas_e_fracao_limitada() {
        let ini = json!({ "fase": "procurando", "fracao": null });
        assert_eq!(aplicar(&ini, r#"{"fase":"baixando","fracao":0.5}"#), Some(json!({ "fase": "baixando", "fracao": 0.5 })));
        assert_eq!(aplicar(&ini, r#"{"fase":"baixando","fracao":7}"#).unwrap()["fracao"], 1.0);
        assert_eq!(aplicar(&ini, r#"{"fase":"instalando","fracao":null}"#).unwrap()["fracao"], Value::Null);
        assert_eq!(aplicar(&ini, r#"{"fase":"pronto"}"#), None); // "pronto" só vem do sinal
        assert_eq!(aplicar(&ini, "lixo"), None);
    }

    #[test]
    fn erro_e_final() {
        let erro = json!({ "fase": "erro", "fracao": null });
        assert_eq!(aplicar(&erro, r#"{"fase":"reiniciando"}"#), None);
    }
}

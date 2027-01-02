//! Janela de configurações do RenanTalk (Tauri).
//!
//! Uso: renantalk-config <pid_do_ditado> <aba> <python> <pasta_do_app>
//!   ou renantalk-config --atualizando ... (popup de atualização: ver atualizando.rs)
//! A tela é `app/ui/index.html` (embutida no binário); os comandos abaixo substituem o
//! servidor HTTP que o Python usava. O processo termina quando a janela fecha.
#![cfg_attr(windows, windows_subsystem = "windows")]

use serde::Serialize;
use serde_json::{json, Value};
use std::fs;
use std::io::{BufRead, BufReader, Write};
use std::net::{TcpListener, TcpStream};
use std::path::PathBuf;
use std::process::Command;
use std::sync::OnceLock;
use tauri::Manager;

mod atualizando;

const LIMITE_VOCAB: usize = 600;
const REPO_URL: &str = "https://github.com/renanrmsantos14/RenanTalk";
const VOCAB_PADRAO: &[&str] = &[
    "Betinhos", "Betinhos Executive Service", "Dataverse", "Power Apps", "Power Automate", "Power BI",
    "SharePoint", "Microsoft 365", "RD Station", "WebResource", "Planner", "Teams", "WhatsApp",
];

struct Ctx {
    pid: u32,
    aba: String,
    python: String,
    app: PathBuf,
}
static CTX: OnceLock<Ctx> = OnceLock::new();

fn ctx() -> &'static Ctx {
    CTX.get().expect("contexto")
}

fn pasta() -> PathBuf {
    if cfg!(windows) {
        PathBuf::from(std::env::var("APPDATA").unwrap_or_default()).join("RenanTalk")
    } else {
        std::env::var("XDG_CONFIG_HOME")
            .map(PathBuf::from)
            .unwrap_or_else(|_| PathBuf::from(std::env::var("HOME").unwrap_or_default()).join(".config"))
            .join("RenanTalk")
    }
}

fn ler_chave() -> String {
    fs::read_to_string(pasta().join("chave.txt")).unwrap_or_default().trim().to_string()
}

fn mascarar(chave: &str) -> String {
    if chave.chars().count() > 8 {
        let ini: String = chave.chars().take(4).collect();
        let fim: String = chave.chars().rev().take(4).collect::<Vec<_>>().into_iter().rev().collect();
        format!("{ini}{}{fim}", "•".repeat(10))
    } else {
        String::new()
    }
}

/// Arquivos que se mostraram ilegíveis nesta execução (nome → a cópia .bak foi feita). Seguem travados até reabrir a
/// janela, mesmo que consertados: a tela ficou sem o conteúdo deles e gravaria uma lista vazia por cima.
type Travas = std::collections::BTreeMap<String, bool>;
static TRAVAS: std::sync::Mutex<Travas> = std::sync::Mutex::new(Travas::new());
const ARQ_VOCAB: &str = "vocabulario.txt";
const ARQ_AJUSTES: &str = "ajustes.json";
const ARQ_SUBST: &str = "substituicoes.txt";

/// Conteúdo sem o BOM; ausente é "" (primeira vez). Erro passageiro de leitura tem mais duas chances.
fn ler_texto(arq: &std::path::Path) -> std::io::Result<String> {
    use std::io::ErrorKind::{InvalidData, NotFound};
    let mut tentativa = 0;
    loop {
        match fs::read_to_string(arq) {
            Ok(t) => return Ok(t.trim_start_matches('\u{feff}').to_string()),
            Err(e) if e.kind() == NotFound => return Ok(String::new()),
            Err(e) if e.kind() == InvalidData || tentativa == 2 => return Err(e),
            Err(_) => {
                tentativa += 1;
                std::thread::sleep(std::time::Duration::from_millis(30));
            }
        }
    }
}

/// `None` se o arquivo está ilegível: na primeira vez copia para `.bak` e trava. O original não é tocado.
fn abrir_texto(travas: &mut Travas, arq: &std::path::Path, valido: fn(&str) -> bool) -> Option<String> {
    let nome = arq.file_name()?.to_string_lossy().into_owned();
    if travas.contains_key(&nome) {
        return None;
    }
    match ler_texto(arq) {
        Ok(t) if valido(&t) => Some(t),
        _ => {
            let mut copia = arq.as_os_str().to_owned();
            copia.push(".bak");
            travas.insert(nome, fs::copy(arq, copia).is_ok());
            None
        }
    }
}

fn abrir_da_pasta(nome: &str, valido: fn(&str) -> bool) -> Option<String> {
    let mut travas = TRAVAS.lock().unwrap_or_else(|e| e.into_inner());
    abrir_texto(&mut travas, &pasta().join(nome), valido)
}

fn recusa_ilegivel(nome: &str) -> Value {
    json!({ "ok": false, "erro": format!("{nome} está ilegível: não gravei por cima. Corrija o arquivo e reabra a janela.") })
}

fn termos_de(texto: &str) -> Vec<String> {
    texto.lines().map(str::trim).filter(|l| !l.is_empty() && !l.starts_with('#')).map(String::from).collect()
}

/// Vocabulário novo sobre o arquivo antigo: comentários e linhas vazias ficam onde estão, termo removido sai e
/// termo novo vai para o fim.
fn mesclar_vocab(antigo: &str, termos: &[String]) -> String {
    let mut faltam: Vec<&str> = termos.iter().map(|t| t.trim()).filter(|t| !t.is_empty()).collect();
    let mut linhas: Vec<&str> = Vec::new();
    for linha in antigo.lines() {
        let l = linha.trim();
        if l.is_empty() || l.starts_with('#') {
            linhas.push(linha);
        } else if let Some(i) = faltam.iter().position(|t| *t == l) {
            linhas.push(faltam.remove(i));
        }
    }
    linhas.extend(faltam);
    linhas.join("\n") + "\n"
}

fn ler_vocabulario() -> Vec<String> {
    let arq = pasta().join("vocabulario.txt");
    if !arq.exists() {
        let _ = fs::create_dir_all(pasta());
        let _ = fs::write(&arq, VOCAB_PADRAO.join("\n") + "\n");
    }
    termos_de(&abrir_da_pasta(ARQ_VOCAB, |_| true).unwrap_or_default())
}

#[cfg(windows)]
fn memoria_mb(pid: u32) -> Option<u64> {
    use windows_sys::Win32::Foundation::CloseHandle;
    use windows_sys::Win32::System::ProcessStatus::{GetProcessMemoryInfo, PROCESS_MEMORY_COUNTERS, PROCESS_MEMORY_COUNTERS_EX};
    use windows_sys::Win32::System::Threading::{OpenProcess, PROCESS_QUERY_LIMITED_INFORMATION, PROCESS_VM_READ};
    unsafe {
        let h = OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION | PROCESS_VM_READ, 0, pid);
        if h.is_null() {
            return None;
        }
        let mut c: PROCESS_MEMORY_COUNTERS_EX = std::mem::zeroed();
        c.cb = std::mem::size_of::<PROCESS_MEMORY_COUNTERS_EX>() as u32;
        let ok = GetProcessMemoryInfo(h, &mut c as *mut _ as *mut PROCESS_MEMORY_COUNTERS, c.cb);
        CloseHandle(h);
        (ok != 0).then(|| (c.PrivateUsage / 1_048_576) as u64)
    }
}

#[cfg(not(windows))]
fn memoria_mb(pid: u32) -> Option<u64> {
    let s = fs::read_to_string(format!("/proc/{pid}/status")).ok()?;
    let linha = s.lines().find(|l| l.starts_with("RssAnon:"))?;
    let kb: u64 = linha.split_whitespace().nth(1)?.parse().ok()?;
    Some((kb as f64 / 1024.0).round() as u64)
}

fn sem_janela(cmd: &mut Command) -> &mut Command {
    #[cfg(windows)]
    {
        use std::os::windows::process::CommandExt;
        cmd.creation_flags(0x0800_0000); // CREATE_NO_WINDOW
    }
    cmd
}

#[derive(Serialize)]
struct Estado {
    versao: String,
    vocab: Vec<String>,
    limite: usize,
    chave: String,
    memoria: Option<u64>,
    ditados_hoje: usize,
    verificacao: String,
    aba: String,
    /// (arquivo ilegível, cópia .bak feita)
    ilegiveis: Vec<(String, bool)>,
}

#[tauri::command]
fn estado() -> Estado {
    let c = ctx();
    let hoje = chrono::Local::now().format("%d/%m/%Y").to_string();
    let (mut ditados, mut verificacao) = (0, String::new());
    if let Ok(f) = fs::File::open(pasta().join("ditado.log")) {
        for linha in BufReader::new(f).lines().map_while(Result::ok) {
            if linha.starts_with(&hoje) && linha.contains("transcrito") {
                ditados += 1;
            }
            if let Some((_, resto)) = linha.split_once("atualização:") {
                let sit = resto.split_whitespace().next().unwrap_or("");
                let sit = match sit { "em_dia" => "em dia", "erro" => "falhou", s => s };
                verificacao = format!("{} · {sit}", linha.chars().take(16).collect::<String>());
            }
        }
    }
    let vocab = ler_vocabulario();
    ler_ajustes_arquivo();
    abrir_da_pasta(ARQ_SUBST, |_| true);
    let ilegiveis = TRAVAS.lock().unwrap_or_else(|e| e.into_inner()).clone().into_iter().collect();
    Estado {
        ilegiveis,
        versao: fs::read_to_string(c.app.join("VERSION")).map(|v| v.trim().to_string()).unwrap_or_else(|_| "0.0.0 · dev".into()),
        vocab,
        limite: LIMITE_VOCAB,
        chave: mascarar(&ler_chave()),
        memoria: if c.pid > 0 { memoria_mb(c.pid) } else { None },
        ditados_hoje: ditados,
        verificacao,
        aba: c.aba.clone(),
    }
}

const MODIFICADORES: [&str; 4] = ["ctrl", "alt", "shift", "win"];

/// Mesma regra do Python (`ajustes.validar_atalho`): 2+ teclas sem repetir, modificadores e no máximo uma tecla.
fn validar_atalho(texto: &str) -> Option<String> {
    let partes: Vec<String> = texto
        .split('+')
        .map(|p| match p.trim().to_lowercase().as_str() {
            "super" | "windows" | "meta" => "win".to_string(),
            o => o.to_string(),
        })
        .collect();
    let mut unicos = partes.clone();
    unicos.sort();
    unicos.dedup();
    if partes.len() < 2 || unicos.len() != partes.len() {
        return None;
    }
    let mods: Vec<&str> = MODIFICADORES.iter().copied().filter(|m| partes.iter().any(|p| p == m)).collect();
    let teclas: Vec<&String> = partes.iter().filter(|p| !MODIFICADORES.contains(&p.as_str())).collect();
    let tecla_ok = |t: &str| {
        (t.len() == 1 && t.chars().all(|c| c.is_ascii_lowercase() || c.is_ascii_digit()))
            || t == "space"
            || (t.len() >= 2 && t.starts_with('f') && !t[1..].starts_with('0') && t[1..].chars().all(|c| c.is_ascii_digit())
                && t[1..].parse::<u8>().map_or(false, |n| (1..=12).contains(&n)))
    };
    // só Shift intercepta a digitação comum (Shift+A); precisa de Ctrl, Alt ou Win
    if mods.iter().all(|m| *m == "shift") || teclas.len() > 1 || teclas.first().map_or(false, |t| !tecla_ok(t)) {
        return None;
    }
    // do sistema: Alt+Shift troca o idioma do teclado (mesmo com Win junto) e o Windows usa quase todo Win+tecla
    let do_sistema = (mods.contains(&"alt") && mods.contains(&"shift")) || (mods == ["win"] && !teclas.is_empty());
    let mut saida: Vec<String> = mods.iter().map(|m| m.to_string()).collect();
    saida.extend(teclas.into_iter().cloned());
    let junto = saida.join("+");
    // atalhos que o próprio app usa (o colar manda Ctrl+V) ou que todo programa usa
    if do_sistema || ATALHOS_PROIBIDOS.contains(&junto.as_str()) {
        return None;
    }
    Some(junto)
}

const ATALHOS_PROIBIDOS: [&str; 8] = ["ctrl+c", "ctrl+v", "ctrl+x", "ctrl+z", "ctrl+a", "ctrl+s", "alt+f4", "alt+space"];

/// Um atalho contido no outro (ctrl+win e ctrl+win+v) faz um disparar no lugar do outro.
fn atalhos_conflitam(a: &str, b: &str) -> bool {
    let ca: Vec<&str> = a.split('+').collect();
    let cb: Vec<&str> = b.split('+').collect();
    ca.iter().all(|x| cb.contains(x)) || cb.iter().all(|x| ca.contains(x))
}

/// Escrita atômica: arquivo temporário e rename, para quem lê (o Python) nunca ver o arquivo pela metade.
fn gravar_atomico(arq: &std::path::Path, texto: &str) -> bool {
    let _ = fs::create_dir_all(pasta());
    let mut tmp = arq.as_os_str().to_owned();
    tmp.push(".tmp");
    let tmp = PathBuf::from(tmp);
    // No Windows o rename falha se o Python estiver lendo o arquivo naquele instante: tenta de novo.
    fs::write(&tmp, texto).is_ok()
        && (0..3).any(|i| {
            if i > 0 {
                std::thread::sleep(std::time::Duration::from_millis(30));
            }
            fs::rename(&tmp, arq).is_ok()
        })
}

/// Arquivo vazio vale como sem ajustes; `None` é texto que não é um objeto JSON.
fn objeto_de(texto: &str) -> Option<serde_json::Map<String, Value>> {
    if texto.trim().is_empty() {
        return Some(serde_json::Map::new());
    }
    serde_json::from_str::<Value>(texto).ok()?.as_object().cloned()
}

/// `None`: ajustes.json ilegível (não gravar por cima).
fn ler_ajustes_arquivo() -> Option<serde_json::Map<String, Value>> {
    objeto_de(&abrir_da_pasta(ARQ_AJUSTES, |t| objeto_de(t).is_some())?)
}

const CORES_LUZ: [&str; 4] = ["azul", "verde", "roxo", "ambar"];
const ESPESSURAS: [&str; 3] = ["fina", "media", "grossa"];
const POSICOES: [&str; 2] = ["embaixo", "topo"];
const TEMAS: [&str; 3] = ["sistema", "claro", "escuro"];
const MODOS: [&str; 4] = ["literal", "revisado", "formal", "whatsapp"];
/// (chave, padrão, para que serve): nenhum atalho pode repetir nem conter outro (mesma regra do Python).
const ATALHOS: [(&str, &str, &str); 4] = [
    ("atalho_ditar", "ctrl+win", "ditar"),
    ("atalho_colar", "alt+win+v", "colar o último ditado"),
    ("atalho_traduzir", "shift+win", "traduzir"),
    ("atalho_corrigir", "alt+win+c", "corrigir falando"),
];
const ATALHO_FIXO: &str = "atalho_ditar"; // só troca de teclas: sem ele o app não serve para nada

/// Atalhos desligados (`atalhos_desligados`): não disparam nem ocupam teclas; a combinação fica guardada para religar.
fn desligados_normalizados(bruto: Option<&Value>) -> Vec<&'static str> {
    let lista = bruto.and_then(Value::as_array).cloned().unwrap_or_default();
    ATALHOS.iter().map(|(c, _, _)| *c).filter(|c| *c != ATALHO_FIXO && lista.iter().any(|v| v == c)).collect()
}

/// Cada atalho ligado é conferido contra os anteriores ligados; inválido ou em conflito volta ao padrão, e fica
/// desligado, com as teclas guardadas, se até o padrão conflitar (igual ao Python).
fn normalizar_atalhos(a: &mut serde_json::Map<String, Value>) {
    let mut desligados = desligados_normalizados(a.get("atalhos_desligados"));
    let mut validos: Vec<String> = vec![];
    for (chave, padrao, _) in ATALHOS {
        let proprio = a.get(chave).and_then(Value::as_str).and_then(validar_atalho).unwrap_or_else(|| padrao.to_string());
        let livre = |t: &String| !validos.iter().any(|o| atalhos_conflitam(t, o));
        let t = if desligados.contains(&chave) {
            proprio
        } else if let Some(t) = [proprio.clone(), padrao.to_string()].into_iter().find(livre) {
            validos.push(t.clone());
            t
        } else {
            desligados.push(chave);
            proprio
        };
        a.insert(chave.into(), json!(t));
    }
    a.insert("atalhos_desligados".into(), json!(desligados));
}

/// Atalho recusado: qual foi e, se a causa é outro atalho, qual está no caminho.
struct Recusa {
    erro: String,
    atalho: &'static str,
    conflito: Option<&'static str>,
}

/// Aplica em `a` os atalhos e os desligados pedidos. Um atalho ligado não pode repetir nem conter outro ligado: o
/// recusado fica como estava e a resposta diz o primeiro deles.
fn aplicar_atalhos(a: &mut serde_json::Map<String, Value>, valores: &serde_json::Map<String, Value>) -> Option<Recusa> {
    if !valores.contains_key("atalhos_desligados") && !ATALHOS.iter().any(|(c, _, _)| valores.contains_key(*c)) {
        return None;
    }
    let mut vigentes = a.clone();
    normalizar_atalhos(&mut vigentes);
    let antes = desligados_normalizados(vigentes.get("atalhos_desligados"));
    let pedidos = valores.get("atalhos_desligados").map_or_else(|| antes.clone(), |v| desligados_normalizados(Some(v)));
    let mut desligados = pedidos.clone();
    let mut recusa = None;
    for (chave, _, _) in ATALHOS {
        let religou = antes.contains(&chave) && !pedidos.contains(&chave);
        let novo = valores.get(chave).and_then(Value::as_str);
        if novo.is_none() && !religou {
            continue;
        }
        let texto = novo.or_else(|| vigentes[chave].as_str()).unwrap_or_default();
        let falha = match validar_atalho(texto) {
            None => Some(Recusa {
                erro: "Atalho inválido: use Ctrl, Alt ou Win com mais uma tecla, e não atalhos do sistema (Alt + Shift, Win + letra, Ctrl + V e parecidos).".into(),
                atalho: chave,
                conflito: None,
            }),
            Some(ok) => {
                let conflito = ATALHOS.iter().filter(|(outra, _, _)| *outra != chave && !pedidos.contains(&chave) && !pedidos.contains(outra))
                    .find_map(|(outra, _, para_que)| {
                        let da_outra = valores.get(*outra).and_then(Value::as_str).and_then(validar_atalho)
                            .or_else(|| vigentes[*outra].as_str().and_then(validar_atalho))?;
                        atalhos_conflitam(&ok, &da_outra).then(|| Recusa {
                            erro: format!("Esse atalho se confunde com o de {para_que} ({da_outra})."),
                            atalho: chave,
                            conflito: Some(*outra),
                        })
                    });
                if conflito.is_none() {
                    a.insert(chave.into(), json!(ok));
                }
                conflito
            }
        };
        if let Some(f) = falha {
            if religou {
                desligados.push(chave); // não coube: continua desligado
            }
            recusa.get_or_insert(f);
        }
    }
    // o desligado por conflito também fica gravado: não religa sozinho quando o conflito acaba
    a.insert("atalhos_desligados".into(), json!(desligados));
    recusa
}
const COMANDOS: [&str; 7] = ["nova_linha", "ponto_final", "virgula", "interrogacao", "abre_parenteses", "fecha_parenteses", "enter"];

/// Liga/desliga dos comandos falados: o que faltar ou não for booleano volta ao padrão (só `enter` nasce desligado);
/// chaves extras ficam.
fn comandos_normalizados(bruto: Option<&Value>) -> serde_json::Map<String, Value> {
    let mut c = bruto.and_then(Value::as_object).cloned().unwrap_or_default();
    for chave in COMANDOS {
        if !c.get(chave).map_or(false, Value::is_boolean) {
            c.insert(chave.into(), json!(chave != "enter"));
        }
    }
    c
}

/// Luz com os quatro campos válidos (o que faltar ou for inválido volta ao padrão); chaves extras ficam.
fn luz_normalizada(bruto: Option<&Value>) -> serde_json::Map<String, Value> {
    let mut luz = bruto.and_then(Value::as_object).cloned().unwrap_or_default();
    if !luz.get("ligada").map_or(false, Value::is_boolean) {
        luz.insert("ligada".into(), json!(true));
    }
    for (chave, validos, padrao) in [("cor", &CORES_LUZ[..], "azul"), ("espessura", &ESPESSURAS[..], "media"), ("posicao", &POSICOES[..], "embaixo")] {
        if !luz.get(chave).and_then(Value::as_str).map_or(false, |v| validos.contains(&v)) {
            luz.insert(chave.into(), json!(padrao));
        }
    }
    luz
}

/// Modos por aplicativo: nome em minúsculas, sem espaço nas pontas e só com modo válido.
/// Ausente: os padrões; presente mas sem ser objeto: vazio (igual ao Python).
fn modos_apps_normalizados(bruto: Option<&Value>) -> serde_json::Map<String, Value> {
    let Some(bruto) = bruto else {
        return [("outlook", "formal"), ("olk", "formal"), ("whatsapp", "whatsapp"), ("code", "literal")]
            .into_iter().map(|(k, v)| (k.to_string(), json!(v))).collect();
    };
    let Some(m) = bruto.as_object() else { return serde_json::Map::new() };
    m.iter()
        .filter_map(|(k, v)| {
            let k = k.trim().to_lowercase();
            let v = v.as_str().filter(|v| MODOS.contains(v))?;
            (!k.is_empty()).then(|| (k, json!(v)))
        })
        .collect()
}

/// Ajustes (padrões onde faltar ou for inválido) e a lista de microfones gravada pelo Python.
#[tauri::command]
fn ajustes() -> Value {
    let mut a = ler_ajustes_arquivo().unwrap_or_default();
    for (chave, padrao) in [("volume", 60), ("volume_outros", 30)] {
        let v = a.get(chave).and_then(Value::as_f64).map_or(padrao, |v| v.clamp(0.0, 100.0) as i64);
        a.insert(chave.into(), json!(v));
    }
    if !a.get("microfone").map_or(false, Value::is_string) {
        a.insert("microfone".into(), json!(""));
    }
    if !a.get("idioma").and_then(Value::as_str).map_or(false, |i| ["pt", "auto", "en"].contains(&i)) {
        a.insert("idioma".into(), json!("pt"));
    }
    normalizar_atalhos(&mut a);
    if !a.get("modo").and_then(Value::as_str).map_or(false, |m| MODOS.contains(&m)) {
        a.insert("modo".into(), json!("literal"));
    }
    let apps = modos_apps_normalizados(a.get("modos_apps"));
    a.insert("modos_apps".into(), Value::Object(apps));
    let luz = luz_normalizada(a.get("luz"));
    a.insert("luz".into(), Value::Object(luz));
    let comandos = comandos_normalizados(a.get("comandos"));
    a.insert("comandos".into(), Value::Object(comandos));
    if !a.get("tema").and_then(Value::as_str).map_or(false, |t| TEMAS.contains(&t)) {
        a.insert("tema".into(), json!("sistema"));
    }
    for (chave, padrao) in [("notificacoes", true), ("abaixar_outros", false), ("microfone_pronto", false), ("microfone_pc", false), ("microfone_ouvir", false)] {
        if !a.get(chave).map_or(false, Value::is_boolean) {
            a.insert(chave.into(), json!(padrao));
        }
    }
    let dispositivos = fs::read_to_string(pasta().join("dispositivos.json"))
        .ok()
        .and_then(|t| serde_json::from_str::<Value>(&t).ok())
        .and_then(|v| v.get("dispositivos").cloned())
        .unwrap_or_else(|| json!([]));
    json!({ "ajustes": a, "dispositivos": dispositivos })
}

/// Grava só as chaves editáveis na janela; as outras chaves do arquivo ficam como estão.
/// Escrita atômica: arquivo temporário e rename.
#[tauri::command]
fn salvar_ajustes(valores: serde_json::Map<String, Value>) -> Value {
    let Some(mut a) = ler_ajustes_arquivo() else { return recusa_ilegivel(ARQ_AJUSTES) };
    for chave in ["volume", "volume_outros"] {
        if let Some(v) = valores.get(chave).and_then(Value::as_f64) {
            a.insert(chave.into(), json!(v.clamp(0.0, 100.0).round() as i64));
        }
    }
    if let Some(m) = valores.get("microfone_ouvir_saida").and_then(Value::as_str) {
        a.insert("microfone_ouvir_saida".into(), json!(m.chars().take(200).collect::<String>()));
    }
    if let Some(m) = valores.get("microfone").and_then(Value::as_str) {
        a.insert("microfone".into(), json!(m));
    }
    if let Some(i) = valores.get("idioma").and_then(Value::as_str) {
        if !["pt", "auto", "en"].contains(&i) {
            return json!({ "ok": false, "erro": "Idioma inválido." });
        }
        a.insert("idioma".into(), json!(i));
    }
    if let Some(l) = valores.get("luz") {
        let Some(novo) = l.as_object() else { return json!({ "ok": false, "erro": "Ajuste da luz inválido." }) };
        let mut luz = luz_normalizada(a.get("luz"));
        for (chave, v) in novo {
            let valido = match chave.as_str() {
                "ligada" => v.is_boolean(),
                "cor" => v.as_str().map_or(false, |x| CORES_LUZ.contains(&x)),
                "espessura" => v.as_str().map_or(false, |x| ESPESSURAS.contains(&x)),
                "posicao" => v.as_str().map_or(false, |x| POSICOES.contains(&x)),
                _ => false,
            };
            if !valido {
                return json!({ "ok": false, "erro": "Ajuste da luz inválido." });
            }
            luz.insert(chave.clone(), v.clone());
        }
        a.insert("luz".into(), Value::Object(luz));
    }
    if let Some(novos) = valores.get("comandos") {
        let Some(novos) = novos.as_object() else { return json!({ "ok": false, "erro": "Ajuste dos comandos inválido." }) };
        let mut comandos = comandos_normalizados(a.get("comandos"));
        for (chave, v) in novos {
            if !COMANDOS.contains(&chave.as_str()) || !v.is_boolean() {
                return json!({ "ok": false, "erro": "Ajuste dos comandos inválido." });
            }
            comandos.insert(chave.clone(), v.clone());
        }
        a.insert("comandos".into(), Value::Object(comandos));
    }
    if let Some(t) = valores.get("tema").and_then(Value::as_str) {
        if !TEMAS.contains(&t) {
            return json!({ "ok": false, "erro": "Tema inválido." });
        }
        a.insert("tema".into(), json!(t));
    }
    for chave in ["notificacoes", "abaixar_outros", "microfone_pronto", "microfone_pc", "microfone_ouvir"] {
        if let Some(n) = valores.get(chave).and_then(Value::as_bool) {
            a.insert(chave.into(), json!(n));
        }
    }
    if let Some(m) = valores.get("modo").and_then(Value::as_str) {
        if !MODOS.contains(&m) {
            return json!({ "ok": false, "erro": "Modo de escrita inválido." });
        }
        a.insert("modo".into(), json!(m));
    }
    if let Some(m) = valores.get("modos_apps") {
        if !m.is_object() {
            return json!({ "ok": false, "erro": "Modos por aplicativo inválidos." });
        }
        a.insert("modos_apps".into(), Value::Object(modos_apps_normalizados(Some(m))));
    }
    // Atalho recusado não impede gravar o resto (volume, microfone...): grava e devolve o erro.
    let recusa = aplicar_atalhos(&mut a, &valores);
    let texto = serde_json::to_string_pretty(&Value::Object(a)).unwrap_or_default();
    let gravou = gravar_atomico(&pasta().join("ajustes.json"), &texto);
    match (gravou, recusa) {
        (false, _) => json!({ "ok": false, "erro": "Não consegui salvar os ajustes." }),
        (true, Some(r)) => json!({ "ok": false, "erro": r.erro, "atalho": r.atalho, "conflito": r.conflito }),
        (true, None) => json!({ "ok": true }),
    }
}

// ---------- Histórico (historico.db; o Python grava, esta janela lê e edita) ----------
fn abrir_historico() -> Result<rusqlite::Connection, String> {
    let arq = pasta().join("historico.db");
    if !arq.exists() {
        return Err("vazio".into()); // ainda não houve ditado: lista vazia, sem criar banco
    }
    let con = rusqlite::Connection::open(arq).map_err(|e| e.to_string())?;
    con.busy_timeout(std::time::Duration::from_secs(2)).map_err(|e| e.to_string())?;
    Ok(con)
}

fn erro_historico(e: impl ToString) -> Value {
    json!({ "ok": false, "erro": "Não consegui acessar o histórico agora. Tente de novo.", "detalhe": e.to_string() })
}

/// Ditados do mais novo ao mais antigo; `busca` vazia lista tudo. LIKE simples (sem curingas do usuário).
#[tauri::command]
fn historico_listar(busca: String) -> Value {
    let con = match abrir_historico() {
        Ok(c) => c,
        Err(e) if e == "vazio" => return json!({ "ok": true, "itens": [] }),
        Err(e) => return erro_historico(e),
    };
    let like = format!("%{}%", busca.replace('\\', "\\\\").replace('%', "\\%").replace('_', "\\_"));
    let r = (|| -> rusqlite::Result<Vec<Value>> {
        let mut st = con.prepare(
            "SELECT id, criado_em, texto, original, app, modo, idioma, duracao_s, palavras, editado FROM ditado \
             WHERE texto LIKE ?1 ESCAPE '\\' ORDER BY criado_em DESC, id DESC LIMIT 500",
        )?;
        let linhas = st.query_map([&like], |l| {
            Ok(json!({
                "id": l.get::<_, i64>(0)?, "criado_em": l.get::<_, String>(1)?, "texto": l.get::<_, String>(2)?,
                "original": l.get::<_, String>(3)?, "app": l.get::<_, String>(4)?, "modo": l.get::<_, String>(5)?,
                "idioma": l.get::<_, String>(6)?, "duracao_s": l.get::<_, f64>(7)?, "palavras": l.get::<_, i64>(8)?,
                "editado": l.get::<_, i64>(9)? != 0,
            }))
        })?;
        linhas.collect()
    })();
    match r {
        Ok(itens) => json!({ "ok": true, "itens": itens }),
        Err(e) => erro_historico(e),
    }
}

/// Corrige o texto: marca editado e deixa `original` como está.
#[tauri::command]
fn historico_editar(id: i64, texto: String) -> Value {
    if texto.trim().is_empty() {
        return json!({ "ok": false, "erro": "O texto não pode ficar vazio." });
    }
    let palavras = texto.split_whitespace().count() as i64;
    match abrir_historico().and_then(|c| {
        c.execute("UPDATE ditado SET texto=?1, palavras=?2, editado=1 WHERE id=?3", rusqlite::params![texto, palavras, id])
            .map_err(|e| e.to_string())
    }) {
        Ok(n) => json!({ "ok": n > 0 }),
        Err(e) => erro_historico(e),
    }
}

#[tauri::command]
fn historico_excluir(id: i64) -> Value {
    match abrir_historico().and_then(|c| c.execute("DELETE FROM ditado WHERE id=?1", [id]).map_err(|e| e.to_string())) {
        Ok(n) => json!({ "ok": n > 0 }),
        Err(e) => erro_historico(e),
    }
}

#[tauri::command]
fn historico_apagar_tudo() -> Value {
    match abrir_historico() {
        Err(e) if e == "vazio" => json!({ "ok": true }),
        r => match r.and_then(|c| {
            c.execute("DELETE FROM ditado", []).map_err(|e| e.to_string())?;
            let _ = c.execute("DELETE FROM sugestao", []); // os termos sugeridos vêm dos ditados: somem junto (a tabela pode não existir)
            Ok(())
        }) {
            Ok(()) => json!({ "ok": true }),
            Err(e) => erro_historico(e),
        },
    }
}

#[tauri::command]
fn salvar_vocab(termos: Vec<String>) -> Value {
    let Some(antigo) = abrir_da_pasta(ARQ_VOCAB, |_| true) else { return recusa_ilegivel(ARQ_VOCAB) };
    if gravar_atomico(&pasta().join(ARQ_VOCAB), &mesclar_vocab(&antigo, &termos)) {
        json!({ "ok": true })
    } else {
        json!({ "ok": false, "erro": "Não consegui gravar o vocabulário." })
    }
}

// ---------- Início (resumo dos ditados e sugestões de termos) ----------
/// Palavras por minuto de quem digita: base da estimativa de tempo poupado.
const PALAVRAS_POR_MIN: f64 = 40.0;

/// Resumo do painel: palavras hoje e nos últimos 7 dias, tempo poupado (palavras ÷ 40 por minuto, menos o tempo
/// falado, nunca negativo), gráfico por dia, último ditado e sugestões novas fora do vocabulário.
fn resumo(con: &rusqlite::Connection, hoje: chrono::NaiveDate, vocab: &[String]) -> rusqlite::Result<Value> {
    let dias: Vec<String> = (0..7u64).rev().map(|i| (hoje - chrono::Days::new(i)).format("%Y-%m-%d").to_string()).collect();
    let mut st = con.prepare("SELECT substr(criado_em, 1, 10), SUM(palavras), SUM(duracao_s) FROM ditado WHERE criado_em >= ?1 GROUP BY 1")?;
    let linhas = st.query_map([&dias[0]], |l| Ok((l.get::<_, String>(0)?, l.get::<_, i64>(1)?, l.get::<_, f64>(2)?)))?;
    let por_dia: std::collections::HashMap<String, (i64, f64)> = linhas.filter_map(Result::ok).map(|(d, p, s)| (d, (p, s))).collect();
    let palavras_dia = |d: &String| por_dia.get(d).map_or(0, |v| v.0);
    let semana: i64 = dias.iter().map(palavras_dia).sum();
    let falado_s: f64 = dias.iter().filter_map(|d| por_dia.get(d)).map(|v| v.1).sum();
    let poupado_s = (semana as f64 / PALAVRAS_POR_MIN * 60.0 - falado_s).max(0.0).round();
    let total: i64 = con.query_row("SELECT COUNT(*) FROM ditado", [], |l| l.get(0))?;
    let ultimo = con
        .query_row("SELECT id, criado_em, texto, app FROM ditado ORDER BY criado_em DESC, id DESC LIMIT 1", [], |l| {
            Ok(json!({ "id": l.get::<_, i64>(0)?, "criado_em": l.get::<_, String>(1)?, "texto": l.get::<_, String>(2)?, "app": l.get::<_, String>(3)? }))
        })
        .ok();
    // banco sem a tabela (criado antes dela): sem sugestões, sem erro
    let conhecidos: Vec<String> = vocab.iter().map(|t| t.to_lowercase()).collect();
    let sugestoes: Vec<Value> = (|| -> rusqlite::Result<Vec<Value>> {
        let mut st = con.prepare("SELECT termo, motivo, contagem FROM sugestao WHERE estado = 'nova' ORDER BY contagem DESC, termo LIMIT 30")?;
        let l = st.query_map([], |l| Ok((l.get::<_, String>(0)?, l.get::<_, String>(1)?, l.get::<_, i64>(2)?)))?;
        Ok(l.filter_map(Result::ok)
            .filter(|(t, _, _)| !conhecidos.contains(&t.to_lowercase()))
            .take(8)
            .map(|(t, m, c)| json!({ "termo": t, "motivo": m, "contagem": c }))
            .collect())
    })()
    .unwrap_or_default();
    Ok(json!({
        "ok": true, "vazio": total == 0, "hoje": palavras_dia(&dias[6]), "semana": semana, "poupado_s": poupado_s,
        "dias": dias.iter().map(|d| json!({ "dia": d, "palavras": palavras_dia(d) })).collect::<Vec<_>>(),
        "ultimo": ultimo, "sugestoes": sugestoes,
    }))
}

#[tauri::command]
fn inicio() -> Value {
    let hoje = chrono::Local::now().date_naive();
    match abrir_historico() {
        Err(e) if e == "vazio" => json!({ "ok": true, "vazio": true, "hoje": 0, "semana": 0, "poupado_s": 0, "dias": [], "ultimo": null, "sugestoes": [] }),
        Err(e) => erro_historico(e),
        Ok(con) => resumo(&con, hoje, &ler_vocabulario()).unwrap_or_else(erro_historico),
    }
}

/// Aceitar acrescenta o termo ao vocabulario.txt (sem duplicar, mantendo comentários) e marca `aceita`;
/// ignorar só marca `ignorada`. Devolve o vocabulário atual quando aceita.
#[tauri::command]
fn sugestao_resolver(termo: String, acao: String) -> Value {
    let termo = termo.trim().to_string();
    if termo.is_empty() || !["aceitar", "ignorar"].contains(&acao.as_str()) {
        return json!({ "ok": false, "erro": "Pedido inválido." });
    }
    let aceitar = acao == "aceitar";
    if aceitar && !ler_vocabulario().iter().any(|t| t.to_lowercase() == termo.to_lowercase()) {
        let arq = pasta().join(ARQ_VOCAB);
        let Some(mut texto) = abrir_da_pasta(ARQ_VOCAB, |_| true) else { return recusa_ilegivel(ARQ_VOCAB) };
        if !texto.is_empty() && !texto.ends_with('\n') {
            texto.push('\n');
        }
        texto.push_str(&format!("{termo}\n"));
        if !gravar_atomico(&arq, &texto) {
            return json!({ "ok": false, "erro": "Não consegui gravar o vocabulário." });
        }
    }
    let marcado = match abrir_historico() {
        Err(e) if e == "vazio" => Ok(()),
        r => r.and_then(|c| {
            c.execute_batch("CREATE TABLE IF NOT EXISTS sugestao(termo TEXT PRIMARY KEY, motivo TEXT NOT NULL DEFAULT '', contagem INTEGER NOT NULL DEFAULT 0, estado TEXT NOT NULL DEFAULT 'nova')")
                .and_then(|_| c.execute(
                    "INSERT INTO sugestao(termo, estado) VALUES(?1, ?2) ON CONFLICT(termo) DO UPDATE SET estado = excluded.estado",
                    rusqlite::params![termo, if aceitar { "aceita" } else { "ignorada" }],
                ))
                .map(|_| ())
                .map_err(|e| e.to_string())
        }),
    };
    match marcado {
        Ok(()) => json!({ "ok": true, "vocab": ler_vocabulario() }),
        Err(e) => erro_historico(e),
    }
}

// ---------- Substituições (substituicoes.txt: `quando eu disser => escreva`, uma por linha) ----------
#[derive(Serialize, serde::Deserialize)]
struct Regra {
    quando: String,
    escreva: String,
}

/// Mesmo formato do Python (`substituicoes.ler_regras`); o `\n` do lado direito segue como está no arquivo.
fn parse_regras(texto: &str) -> Vec<Regra> {
    texto
        .lines()
        .filter_map(|l| {
            let (q, e) = l.split_once("=>")?;
            let (q, e) = (q.trim(), e.trim());
            (!q.is_empty() && !q.starts_with('#') && !e.is_empty()).then(|| Regra { quando: q.into(), escreva: e.into() })
        })
        .collect()
}

#[tauri::command]
fn substituicoes_ler() -> Value {
    let Some(texto) = abrir_da_pasta(ARQ_SUBST, |_| true) else { return recusa_ilegivel(ARQ_SUBST) };
    json!({ "ok": true, "regras": parse_regras(&texto) })
}

/// Reescreve o arquivo inteiro com as regras recebidas (comentários do arquivo não são mantidos).
#[tauri::command]
fn substituicoes_salvar(regras: Vec<Regra>) -> Value {
    if regras.len() > 200 {
        return json!({ "ok": false, "erro": "Cabem até 200 regras." });
    }
    let mut vistas: Vec<String> = Vec::new();
    let mut texto = String::new();
    for r in &regras {
        let (q, e) = (r.quando.trim(), r.escreva.trim().replace("\r\n", "\\n").replace('\n', "\\n"));
        if q.is_empty() || e.is_empty() || q.contains("=>") || q.contains('\n') || q.starts_with('#') || q.chars().count() > 200 || e.chars().count() > 500 {
            return json!({ "ok": false, "erro": "Cada regra precisa de “quando eu disser” e “escreva”, sem “=>” nem # no começo." });
        }
        let chave = q.split_whitespace().collect::<Vec<_>>().join(" ").to_lowercase();
        if vistas.contains(&chave) {
            return json!({ "ok": false, "erro": format!("Já existe uma regra para “{q}”.") });
        }
        vistas.push(chave);
        texto.push_str(&format!("{q} => {e}\n"));
    }
    if abrir_da_pasta(ARQ_SUBST, |_| true).is_none() {
        return recusa_ilegivel(ARQ_SUBST);
    }
    if gravar_atomico(&pasta().join(ARQ_SUBST), &texto) {
        json!({ "ok": true })
    } else {
        json!({ "ok": false, "erro": "Não consegui salvar as regras." })
    }
}

#[tauri::command]
async fn salvar_chave(chave: String) -> Value {
    let k = chave.trim().to_string();
    if !k.starts_with("gsk_") {
        return json!({ "ok": false, "erro": "A chave da Groq começa com gsk_." });
    }
    let resp = ureq::get("https://api.groq.com/openai/v1/models")
        .set("Authorization", &format!("Bearer {k}"))
        .set("User-Agent", "renantalk/1.0")
        .timeout(std::time::Duration::from_secs(15))
        .call();
    match resp {
        Ok(_) => {
            let arq = pasta().join("chave.txt");
            let _ = fs::create_dir_all(pasta());
            if fs::File::create(&arq).and_then(|mut f| f.write_all(k.as_bytes())).is_err() {
                return json!({ "ok": false, "erro": "Não consegui gravar a chave." });
            }
            #[cfg(unix)]
            {
                use std::os::unix::fs::PermissionsExt;
                let _ = fs::set_permissions(&arq, fs::Permissions::from_mode(0o600)); // só o seu usuário lê
            }
            json!({ "ok": true, "chave": mascarar(&k) })
        }
        Err(ureq::Error::Status(401 | 403, _)) => json!({ "ok": false, "erro": "A Groq recusou essa chave." }),
        Err(ureq::Error::Status(c, _)) => json!({ "ok": false, "erro": format!("A Groq respondeu erro {c}.") }),
        Err(_) => json!({ "ok": false, "erro": "Sem conexão com a Groq. Tente de novo." }),
    }
}

/// Reaproveita o atualizador em Python (o mesmo do ciclo automático).
#[tauri::command]
async fn atualizar() -> Value {
    let c = ctx();
    let saida = sem_janela(
        Command::new(&c.python).arg(c.app.join("atualizar_cli.py")).arg(c.pid.to_string()).current_dir(&c.app),
    )
    .output();
    match saida {
        Ok(o) => serde_json::from_slice(&o.stdout).unwrap_or_else(|_| json!({ "situacao": "erro", "detalhe": "resposta inválida" })),
        Err(e) => json!({ "situacao": "erro", "detalhe": e.to_string() }),
    }
}

/// Modelo offline: o Python sabe se está pronto e grava o andamento do download (offline_cli.py).
#[tauri::command]
async fn offline_estado() -> Value {
    let c = ctx();
    let saida = sem_janela(Command::new(&c.python).arg(c.app.join("offline_cli.py")).arg("estado").current_dir(&c.app)).output();
    match saida {
        Ok(o) => serde_json::from_slice(&o.stdout).unwrap_or_else(|_| json!({ "erro": "resposta inválida" })),
        Err(e) => json!({ "erro": e.to_string() }),
    }
}

/// Começa o download e volta na hora; ele segue mesmo se a janela fechar.
#[tauri::command]
fn offline_baixar() -> Value {
    let c = ctx();
    let r = sem_janela(Command::new(&c.python).arg(c.app.join("offline_cli.py")).arg("baixar").current_dir(&c.app)).spawn();
    json!({ "ok": r.is_ok() })
}

/// Microfone do celular (só Windows): o ditado grava o estado em microfone_estado.json (ver app/microfone.py).
/// Estado de um ditado que não está mais rodando vale como "parado".
#[tauri::command]
fn mic_estado() -> Value {
    if !cfg!(windows) {
        return json!({ "suportado": false });
    }
    let ler = |nome: &str| fs::read_to_string(pasta().join(nome)).unwrap_or_default();
    let v: Value = serde_json::from_str(&ler("microfone_estado.json")).unwrap_or_default();
    let pid: Option<u32> = ler("ditado.pid").trim().parse().ok();
    let rodando = pid.map_or(false, |p| memoria_mb(p).is_some() && v["pid"].as_u64() == Some(u64::from(p)));
    let texto = |chave: &str| if rodando { v[chave].as_str().unwrap_or_default() } else { "" };
    let aj = ler_ajustes_arquivo().unwrap_or_default();
    let ligado = |chave: &str| aj.get(chave).and_then(Value::as_bool).unwrap_or(false);
    let estado = if rodando { texto("estado") } else { "parado" };
    let numero = |chave: &str| if rodando { v[chave].as_f64().unwrap_or(0.0) } else { 0.0 };
    json!({
        "suportado": true, "ativo": ligado("microfone_pc"), "ouvir": ligado("microfone_ouvir"),
        "ouvindo": rodando && v["ouvindo"].as_bool().unwrap_or(false), "estado": estado, "detalhe": texto("detalhe"),
        "qr": texto("qr"), "nivel": numero("nivel"), "desde": numero("desde"),
        "saida": aj.get("microfone_ouvir_saida").and_then(Value::as_str).unwrap_or_default(),
        "saidas": serde_json::from_str::<Value>(&ler("dispositivos.json")).ok().map_or(json!([]), |d| d["saidas"].clone()),
    })
}

/// Troca a chave do pareamento; o ditado percebe e reabre o receptor com o QR novo.
#[tauri::command]
async fn mic_nova_chave() -> Value {
    let c = ctx();
    let saida = sem_janela(Command::new(&c.python).arg(c.app.join("microfone.py")).arg("nova-chave").current_dir(&c.app)).output();
    json!({ "ok": saida.map_or(false, |o| o.status.success()) })
}

#[tauri::command]
fn abrir(alvo: String) -> Value {
    let destino = match alvo.as_str() {
        "log" => pasta().join("ditado.log").to_string_lossy().into_owned(),
        "repo" => REPO_URL.into(),
        "groq" => "https://console.groq.com/keys".into(),
        "vbcable" => "https://vb-audio.com/Cable/".into(),
        _ => return json!({ "ok": false }),
    };
    let r = if cfg!(windows) {
        sem_janela(Command::new("explorer").arg(&destino)).spawn()
    } else {
        Command::new("xdg-open").arg(&destino).spawn()
    };
    json!({ "ok": r.is_ok() })
}

#[tauri::command]
fn mostrar(janela: tauri::WebviewWindow) {
    let _ = janela.show();
    let _ = janela.set_focus();
}

#[tauri::command]
fn fechar(app: tauri::AppHandle) {
    app.exit(0);
}

/// Porta que garante uma janela só. Não usar 47819: é a do RenanDrop, e com ele aberto a janela saía calada.
const PORTA_JANELA: &str = "127.0.0.1:47843";

/// Pega a porta da janela única. Ocupada: pede à janela aberta para aparecer. Se ela responder "ok", esta sai;
/// se responder "sai" (é de versão antiga, o exe foi trocado pela atualização), espera a porta soltar e abre a nova.
fn pegar_trava() -> Option<TcpListener> {
    if let Ok(l) = TcpListener::bind(PORTA_JANELA) {
        return Some(l);
    }
    // quem clicou é este processo: deixa a janela aberta (outro processo) tomar o foco
    #[cfg(windows)]
    unsafe {
        windows_sys::Win32::UI::WindowsAndMessaging::AllowSetForegroundWindow(windows_sys::Win32::UI::WindowsAndMessaging::ASFW_ANY);
    }
    if pedir_para_outra(PORTA_JANELA).as_deref() == Some("ok") {
        return None;
    }
    // a antiga está fechando (ou não respondeu): tenta a porta por até 5 s
    for _ in 0..50 {
        std::thread::sleep(std::time::Duration::from_millis(100));
        if let Ok(l) = TcpListener::bind(PORTA_JANELA) {
            return Some(l);
        }
    }
    None
}

fn pedir_para_outra(endereco: &str) -> Option<String> {
    let mut s = TcpStream::connect_timeout(&endereco.parse().ok()?, std::time::Duration::from_millis(500)).ok()?;
    s.set_read_timeout(Some(std::time::Duration::from_secs(3))).ok()?;
    s.write_all(b"mostrar\n").ok()?;
    let mut r = String::new();
    BufReader::new(s).read_line(&mut r).ok()?;
    Some(r.trim().to_string())
}

/// Data do exe no disco quando esta instância abriu; se mudar, a atualização trocou o arquivo.
fn data_do_exe() -> Option<std::time::SystemTime> {
    static CAMINHO: OnceLock<Option<PathBuf>> = OnceLock::new();
    let p = CAMINHO.get_or_init(|| std::env::current_exe().ok()).as_ref()?;
    fs::metadata(p).and_then(|m| m.modified()).ok()
}

/// Exe trocado depois que esta instância abriu (atualização): ela é de versão antiga.
fn versao_antiga(ao_abrir: Option<std::time::SystemTime>, agora: Option<std::time::SystemTime>) -> bool {
    matches!((ao_abrir, agora), (Some(a), Some(b)) if a != b) || (ao_abrir.is_some() && agora.is_none())
}

/// Atende quem tentou abrir outra janela: traz esta para frente ou, se for de versão antiga, fecha para dar lugar à nova.
fn atender_outras_aberturas(trava: TcpListener, app: tauri::AppHandle) {
    let ao_abrir = data_do_exe();
    std::thread::spawn(move || {
        for conexao in trava.incoming() {
            let Ok(mut s) = conexao else { continue };
            let _ = s.set_read_timeout(Some(std::time::Duration::from_secs(2)));
            let mut pedido = String::new();
            let _ = BufReader::new(&s).read_line(&mut pedido);
            if pedido.trim() != "mostrar" {
                continue;
            }
            if versao_antiga(ao_abrir, data_do_exe()) {
                let _ = s.write_all(b"sai\n");
                drop(s);
                app.exit(0);
                return;
            }
            if let Some(j) = app.get_webview_window("main") {
                let _ = j.unminimize();
                let _ = j.show();
                let _ = j.set_focus();
            }
            let _ = s.write_all(b"ok\n");
        }
    });
}

/// Aberto sozinho (sem o PID do ditado), sobe o ditado também; o mutex dele evita duplicata.
fn iniciar_ditado(app: &std::path::Path) {
    let script = app.join("ditado.pyw");
    if !script.exists() {
        return;
    }
    let mut cmd = if cfg!(windows) {
        let mut c = Command::new("pyw");
        c.arg("-3");
        c
    } else {
        Command::new("python3")
    };
    let _ = cmd.arg(&script).current_dir(app).spawn();
}

fn main() {
    let args: Vec<String> = std::env::args().collect();
    let contexto = tauri::generate_context!(); // um só: os dois modos usam a mesma tela embutida
    // O popup de atualização não disputa a trava: abre junto com a janela, se ela estiver aberta.
    if args.get(1).map(String::as_str) == Some(atualizando::ARG) {
        atualizando::rodar(&args[2..], contexto);
        return;
    }
    // Uma janela por vez: a porta fica presa enquanto esta instância vive. Se já houver uma, ela aparece
    // (ou fecha, se for de versão antiga) em vez de esta sair calada.
    let Some(trava) = pegar_trava() else { return };
    let app_dir = args.get(4).map(PathBuf::from).unwrap_or_else(|| {
        std::env::current_exe().ok().and_then(|p| p.parent().map(PathBuf::from)).unwrap_or_default()
    });
    let _ = CTX.set(Ctx {
        pid: args.get(1).and_then(|p| p.parse().ok()).unwrap_or(0),
        aba: args.get(2).cloned().unwrap_or_else(|| "inicio".into()),
        python: args.get(3).cloned().unwrap_or_else(|| if cfg!(windows) { "python".into() } else { "python3".into() }),
        app: app_dir,
    });
    if ctx().pid == 0 {
        iniciar_ditado(&ctx().app);
    }
    tauri::Builder::default()
        .invoke_handler(tauri::generate_handler![estado, ajustes, salvar_ajustes, historico_listar, historico_editar, historico_excluir, historico_apagar_tudo, salvar_vocab, inicio, sugestao_resolver, substituicoes_ler, substituicoes_salvar, salvar_chave, atualizar, offline_estado, offline_baixar, mic_estado, mic_nova_chave, abrir, mostrar, fechar])
        .setup(|app| {
            // a janela vem do tauri.conf.json com "create": false (o popup usa o mesmo binário sem ela)
            tauri::WebviewWindowBuilder::from_config(app, &app.config().app.windows[0])?.build()?;
            // rede de segurança: se a página não pedir para aparecer, mostra assim mesmo
            let j = app.get_webview_window("main").expect("janela");
            std::thread::spawn(move || {
                std::thread::sleep(std::time::Duration::from_millis(1500));
                let _ = j.show();
            });
            atender_outras_aberturas(trava, app.handle().clone());
            Ok(())
        })
        .run(contexto)
        .expect("erro ao abrir a janela");
}

#[cfg(test)]
mod testes {
    use super::*;

    #[test]
    fn versao_antiga_so_quando_o_exe_muda_ou_some() {
        let t = std::time::SystemTime::UNIX_EPOCH;
        let depois = t + std::time::Duration::from_secs(60);
        assert!(!versao_antiga(Some(t), Some(t)));
        assert!(versao_antiga(Some(t), Some(depois)));
        assert!(versao_antiga(Some(t), None));
        assert!(!versao_antiga(None, None));
        assert!(!versao_antiga(None, Some(t)));
    }

    #[test]
    fn segunda_abertura_recebe_resposta_da_primeira() {
        let l = TcpListener::bind("127.0.0.1:0").unwrap();
        let end = l.local_addr().unwrap().to_string();
        std::thread::spawn(move || {
            let (mut s, _) = l.accept().unwrap();
            let mut p = String::new();
            BufReader::new(&s).read_line(&mut p).unwrap();
            assert_eq!(p.trim(), "mostrar");
            s.write_all(b"ok\n").unwrap();
        });
        assert_eq!(pedir_para_outra(&end).as_deref(), Some("ok"));
    }

    #[test]
    fn atalho_mesma_regra_do_python() {
        assert_eq!(validar_atalho("Super+Ctrl").as_deref(), Some("ctrl+win"));
        assert_eq!(validar_atalho("alt+win+v").as_deref(), Some("alt+win+v"));
        assert_eq!(validar_atalho("ctrl+f12").as_deref(), Some("ctrl+f12"));
        for ruim in ["ctrl", "d+e", "shift+a", "shift+space", "ctrl+v", "V+Ctrl", "alt+f4", "ctrl+f01", "ctrl+f+1", "ctrl+f13", "alt+shift+win", "alt+shift", "win+l", "win+space", "alt+space"] {
            assert_eq!(validar_atalho(ruim), None, "{ruim}");
        }
    }

    #[test]
    fn atalho_contido_no_outro_conflita() {
        assert!(atalhos_conflitam("ctrl+win", "ctrl+win+v"));
        assert!(atalhos_conflitam("ctrl+win+v", "ctrl+win"));
        assert!(!atalhos_conflitam("ctrl+win", "alt+win+v"));
    }

    fn banco(linhas: &[(&str, &str, i64, f64)]) -> rusqlite::Connection {
        let con = rusqlite::Connection::open_in_memory().unwrap();
        con.execute_batch(
            "CREATE TABLE ditado(id INTEGER PRIMARY KEY, criado_em TEXT NOT NULL, texto TEXT NOT NULL, original TEXT NOT NULL DEFAULT '', app TEXT NOT NULL DEFAULT '', palavras INTEGER NOT NULL DEFAULT 0, duracao_s REAL NOT NULL DEFAULT 0);",
        )
        .unwrap();
        for (quando, texto, palavras, dur) in linhas {
            con.execute("INSERT INTO ditado(criado_em, texto, palavras, duracao_s) VALUES(?1,?2,?3,?4)", rusqlite::params![quando, texto, palavras, dur]).unwrap();
        }
        con
    }

    #[test]
    fn resumo_conta_hoje_semana_e_poupado() {
        let hoje = chrono::NaiveDate::from_ymd_opt(2026, 11, 26).unwrap();
        // 80 palavras em 20 s hoje + 40 em 10 s há 6 dias; 500 palavras há 7 dias ficam de fora
        let con = banco(&[("2026-11-26T09:00:00", "a", 80, 20.0), ("2026-11-20T10:00:00", "b", 40, 10.0), ("2026-11-19T10:00:00", "c", 500, 5.0)]);
        let r = resumo(&con, hoje, &[]).unwrap();
        assert_eq!((r["hoje"].as_i64(), r["semana"].as_i64(), r["vazio"].as_bool()), (Some(80), Some(120), Some(false)));
        assert_eq!(r["poupado_s"].as_f64(), Some(120.0 / 40.0 * 60.0 - 30.0));
        assert_eq!(r["dias"].as_array().unwrap().len(), 7);
        assert_eq!(r["dias"][0], json!({ "dia": "2026-11-20", "palavras": 40 }));
        assert_eq!(r["ultimo"]["texto"], "a");
    }

    #[test]
    fn resumo_poupado_nunca_negativo_e_banco_sem_tabela_de_sugestao() {
        let hoje = chrono::NaiveDate::from_ymd_opt(2026, 11, 26).unwrap();
        let con = banco(&[("2026-11-26T09:00:00", "oi", 2, 60.0)]);
        let r = resumo(&con, hoje, &[]).unwrap();
        assert_eq!(r["poupado_s"].as_f64(), Some(0.0));
        assert_eq!(r["sugestoes"], json!([]));
        assert_eq!(resumo(&banco(&[]), hoje, &[]).unwrap()["vazio"], true);
    }

    #[test]
    fn sugestoes_so_novas_e_fora_do_vocabulario() {
        let hoje = chrono::NaiveDate::from_ymd_opt(2026, 11, 26).unwrap();
        let con = banco(&[]);
        con.execute_batch(
            "CREATE TABLE sugestao(termo TEXT PRIMARY KEY, motivo TEXT NOT NULL DEFAULT '', contagem INTEGER NOT NULL DEFAULT 0, estado TEXT NOT NULL DEFAULT 'nova');
             INSERT INTO sugestao VALUES('Marcondes','frequencia',7,'nova'),('CTF','frequencia',6,'nova'),('Ana','frequencia',9,'ignorada'),('Dataverse','frequencia',5,'nova');",
        )
        .unwrap();
        let r = resumo(&con, hoje, &["dataverse".to_string()]).unwrap();
        let termos: Vec<&str> = r["sugestoes"].as_array().unwrap().iter().map(|s| s["termo"].as_str().unwrap()).collect();
        assert_eq!(termos, ["Marcondes", "CTF"]);
    }

    #[test]
    fn regras_ida_e_volta_do_arquivo() {
        let r = parse_regras("# c\nbom dia => Bom dia, tudo bem?\nlinha => a\\nb\nsem seta\n => x\ny =>\n");
        assert_eq!(r.len(), 2);
        assert_eq!((r[0].quando.as_str(), r[0].escreva.as_str()), ("bom dia", "Bom dia, tudo bem?"));
        assert_eq!(r[1].escreva, "a\\nb");
    }

    #[test]
    fn modos_por_app_normalizados() {
        let m = modos_apps_normalizados(Some(&json!({" Slack ": "whatsapp", "x": "poesia", "": "formal"})));
        assert_eq!(Value::Object(m), json!({"slack": "whatsapp"}));
        assert_eq!(modos_apps_normalizados(None).get("outlook"), Some(&json!("formal")));
        assert!(modos_apps_normalizados(Some(&json!([]))).is_empty());  // igual ao Python
    }

    #[test]
    fn padrao_do_traduzir_nao_conflita_com_os_outros() {
        let (d, c, t) = (ATALHOS[0].1, ATALHOS[1].1, ATALHOS[2].1);
        assert!(!atalhos_conflitam(t, d) && !atalhos_conflitam(t, c) && validar_atalho(t).as_deref() == Some(t));
    }

    #[test]
    fn padroes_dos_atalhos_validos_e_sem_conflito() {
        for (i, (chave, a, _)) in ATALHOS.iter().enumerate() {
            assert_eq!(validar_atalho(a).as_deref(), Some(*a), "{chave}");
            for (_, b, _) in &ATALHOS[i + 1..] {
                assert!(!atalhos_conflitam(a, b), "{a} x {b}");
            }
        }
    }

    fn mapa(v: Value) -> serde_json::Map<String, Value> {
        v.as_object().cloned().unwrap()
    }

    #[test]
    fn atalho_desligado_guarda_a_combinacao_e_libera_as_teclas() {
        let mut a = mapa(json!({"atalho_ditar": "alt+win", "atalho_colar": "ctrl+alt+v", "atalho_corrigir": "alt+win+c", "atalhos_desligados": ["atalho_corrigir", "atalho_ditar", "x"]}));
        normalizar_atalhos(&mut a);
        assert_eq!(a["atalhos_desligados"], json!(["atalho_corrigir"])); // ditar não desliga
        assert_eq!((a["atalho_ditar"].as_str(), a["atalho_corrigir"].as_str()), (Some("alt+win"), Some("alt+win+c")));
        // o padrão do desligado (alt+win+c) não bloqueia quem quer usar as teclas dele
        assert!(aplicar_atalhos(&mut a, &mapa(json!({"atalho_colar": "alt+win+c", "atalho_ditar": "ctrl+win"}))).is_none());
        assert_eq!(a["atalho_colar"], "alt+win+c");
    }

    #[test]
    fn desligar_o_que_esta_no_caminho_e_trocar_na_mesma_gravacao() {
        let mut a = mapa(json!({}));
        let r = aplicar_atalhos(&mut a, &mapa(json!({"atalho_ditar": "shift+win+d"}))).unwrap();
        assert_eq!((r.atalho, r.conflito, a.contains_key("atalho_ditar")), ("atalho_ditar", Some("atalho_traduzir"), false));
        assert!(aplicar_atalhos(&mut a, &mapa(json!({"atalho_ditar": "shift+win+d", "atalhos_desligados": ["atalho_traduzir"]}))).is_none());
        assert_eq!((a["atalho_ditar"].as_str(), &a["atalhos_desligados"]), (Some("shift+win+d"), &json!(["atalho_traduzir"])));
    }

    #[test]
    fn religar_em_conflito_continua_desligado() {
        let mut a = mapa(json!({"atalho_ditar": "alt+win", "atalho_colar": "ctrl+alt+v", "atalho_corrigir": "alt+win+c", "atalhos_desligados": ["atalho_corrigir"]}));
        let r = aplicar_atalhos(&mut a, &mapa(json!({"atalhos_desligados": []}))).unwrap();
        assert_eq!((r.atalho, r.conflito, &a["atalhos_desligados"]), ("atalho_corrigir", Some("atalho_ditar"), &json!(["atalho_corrigir"])));
        // com outra combinação liga na hora
        assert!(aplicar_atalhos(&mut a, &mapa(json!({"atalhos_desligados": [], "atalho_corrigir": "ctrl+alt+c"}))).is_none());
        assert_eq!((a["atalho_corrigir"].as_str(), &a["atalhos_desligados"]), (Some("ctrl+alt+c"), &json!([])));
    }

    #[test]
    fn desligado_por_conflito_nao_bloqueia_nem_religa_sozinho() {
        // traduzir (shift+win) está contido no de ditar: aparece desligado, com as teclas guardadas
        let mut a = mapa(json!({"atalho_ditar": "ctrl+shift+win"}));
        assert!(aplicar_atalhos(&mut a, &mapa(json!({"atalho_corrigir": "shift+win+k"}))).is_none());
        assert!(aplicar_atalhos(&mut a, &mapa(json!({"atalho_ditar": "ctrl+win"}))).is_none());
        normalizar_atalhos(&mut a);
        assert_eq!((a["atalho_corrigir"].as_str(), a["atalho_traduzir"].as_str()), (Some("shift+win+k"), Some("shift+win")));
        assert_eq!(a["atalhos_desligados"], json!(["atalho_traduzir"]));
        // gravar outro ajuste não mexe nos atalhos
        let mut b = mapa(json!({}));
        assert!(aplicar_atalhos(&mut b, &mapa(json!({"volume": 10}))).is_none() && b.is_empty());
    }

    /// Pasta temporária própria de cada teste.
    fn pasta_teste(nome: &str) -> PathBuf {
        let d = std::env::temp_dir().join(format!("renantalk-{nome}-{}", std::process::id()));
        let _ = fs::remove_dir_all(&d);
        fs::create_dir_all(&d).unwrap();
        d
    }

    #[test]
    fn ajustes_ilegivel_vira_bak_e_trava_sem_tocar_no_original() {
        let d = pasta_teste("ilegivel");
        let arq = d.join("ajustes.json");
        fs::write(&arq, "{\"volume\": 10,}").unwrap();
        let valido: fn(&str) -> bool = |t| objeto_de(t).is_some();
        let mut travas = Travas::new();
        assert!(abrir_texto(&mut travas, &arq, valido).is_none());
        assert_eq!(fs::read_to_string(&arq).unwrap(), "{\"volume\": 10,}");
        assert_eq!(fs::read_to_string(d.join("ajustes.json.bak")).unwrap(), "{\"volume\": 10,}");
        assert_eq!(travas.get("ajustes.json"), Some(&true));
        fs::write(&arq, "{}").unwrap(); // consertado com a janela aberta: segue travado
        assert!(abrir_texto(&mut travas, &arq, valido).is_none());
        let _ = fs::remove_dir_all(d);
    }

    #[test]
    fn ausente_vazio_e_bom_sao_legiveis() {
        let d = pasta_teste("legivel");
        let mut travas = Travas::new();
        assert_eq!(abrir_texto(&mut travas, &d.join("nao-existe.json"), |t| objeto_de(t).is_some()).as_deref(), Some(""));
        let arq = d.join("ajustes.json");
        fs::write(&arq, "\u{feff}{\"volume\": 10}").unwrap();
        let t = abrir_texto(&mut travas, &arq, |t| objeto_de(t).is_some()).unwrap();
        assert_eq!(objeto_de(&t).unwrap()["volume"], 10);
        assert!(travas.is_empty() && !d.join("ajustes.json.bak").exists());
        let _ = fs::remove_dir_all(d);
    }

    #[test]
    fn texto_fora_de_utf8_trava() {
        let d = pasta_teste("ansi");
        let arq = d.join("vocabulario.txt");
        fs::write(&arq, b"Jo\xe3o\n").unwrap(); // salvo em ANSI
        let mut travas = Travas::new();
        assert!(abrir_texto(&mut travas, &arq, |_| true).is_none());
        assert_eq!(fs::read(d.join("vocabulario.txt.bak")).unwrap(), b"Jo\xe3o\n");
        let _ = fs::remove_dir_all(d);
    }

    #[test]
    fn vocabulario_mantem_comentarios() {
        let termos = |v: &[&str]| v.iter().map(|t| t.to_string()).collect::<Vec<_>>();
        let antigo = "# clientes\nAna\nBruno\n\n# frota\nSprinter\n";
        assert_eq!(mesclar_vocab(antigo, &termos(&["Ana", "Sprinter", "Galeão"])), "# clientes\nAna\n\n# frota\nSprinter\nGaleão\n");
        assert_eq!(mesclar_vocab("", &termos(&["Ana"])), "Ana\n");
        assert_eq!(mesclar_vocab("# só nota\nAna\n", &[]), "# só nota\n");
    }

    #[test]
    fn comandos_faltando_ficam_ligados() {
        let c = comandos_normalizados(Some(&json!({ "nova_linha": false, "virgula": "x", "extra": 1 })));
        assert_eq!((c["nova_linha"].as_bool(), c["virgula"].as_bool(), c["ponto_final"].as_bool(), c["extra"].as_i64()), (Some(false), Some(true), Some(true), Some(1)));
        let padrao = comandos_normalizados(None);
        assert_eq!((padrao.len(), padrao["enter"].as_bool(), padrao["virgula"].as_bool()), (7, Some(false), Some(true)));
    }
}

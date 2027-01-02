//! Ditado no próprio celular com o TinyASR (só português). `Motor` não depende de Android, para testar no CI;
//! a ligação com o Kotlin (`Motor.kt`) fica em `ponte`.
use std::sync::atomic::{AtomicBool, Ordering::Relaxed};
use tinyasr::{Models, Transcription, DEFAULT_BEAM, DEFAULT_CONTEXT_SCORE};

#[cfg(target_os = "android")]
mod nucleos;
#[cfg(target_os = "android")]
mod ponte;

const NIVEL: f32 = 0.25; // volume (0 a 1) a que a voz baixa é levada, como no PC (app/audio.py)
const GANHO_MAX: f32 = 100.0; // acima disso só sobra ruído de quantização

/// Interrompe a transcrição em andamento na próxima pausa da fala; ela devolve o que já ouviu.
pub static PARAR: AtomicBool = AtomicBool::new(false);

pub struct Motor(Models);

impl Motor {
    /// `linhas`: quantos núcleos rápidos usar; o resultado é o mesmo com qualquer número.
    pub fn carregar(modelo: &str, vad: &str, linhas: usize) -> Result<Motor, String> {
        let mut modelos = Models::load_file(modelo, vad)?;
        modelos.set_threads(linhas.max(1));
        Ok(Motor(modelos))
    }

    /// `pcm`: mono, 16 kHz. `termos`: o vocabulário da pessoa, que o motor passa a preferir. Sem fala, texto vazio.
    pub fn transcrever(&self, pcm: &[i16], termos: &[&str]) -> Result<String, String> {
        let mut t = Transcription::new(&self.0, "pt", DEFAULT_BEAM)?;
        t.set_context_phrases(termos, DEFAULT_CONTEXT_SCORE);
        t.push(&amostras(pcm));
        t.finish();
        let mut texto = String::new();
        for palavra in t.by_ref().take_while(|_| !PARAR.load(Relaxed)).flatten() {
            if !texto.is_empty() && !palavra.join {
                texto.push(' ');
            }
            texto.push_str(&palavra.text);
        }
        Ok(texto.trim().to_owned())
    }
}

/// O áudio de -1 a 1, com a voz baixa amplificada. O ganho vem do percentil 99,5: um estalo não decide.
fn amostras(pcm: &[i16]) -> Vec<f32> {
    if pcm.is_empty() {
        return Vec::new();
    }
    let mut picos: Vec<u16> = pcm.iter().map(|a| a.unsigned_abs()).collect();
    let i = (picos.len() - 1) * 995 / 1000;
    let pico = f32::from(*picos.select_nth_unstable(i).1) / 32768.0;
    let ganho = (NIVEL / pico.max(1e-6)).clamp(1.0, GANHO_MAX);
    pcm.iter().map(|&a| (f32::from(a) / 32768.0 * ganho).clamp(-1.0, 1.0)).collect()
}

#[cfg(test)]
mod testes {
    use super::*;

    #[test]
    fn voz_baixa_sobe_e_voz_normal_fica() {
        let baixa = amostras(&[328, -328, 328, -328]);
        assert!((baixa[0] - NIVEL).abs() < 0.01);
        let normal = amostras(&[16384, -16384]);
        assert!((normal[0] - 0.5).abs() < 0.001);
    }

    #[test]
    fn silencio_e_vazio_nao_estouram() {
        assert!(amostras(&[]).is_empty());
        assert!(amostras(&[0; 100]).iter().all(|&a| a == 0.0));
    }
}

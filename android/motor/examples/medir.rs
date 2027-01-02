//! Transcreve WAVs (mono, 16 kHz) e escreve "arquivo<TAB>texto"; os tempos saem no stderr.
//! medir <modelo.tzf> <silero_vad.onnx> <vocabulario.txt ou -> <arquivo.wav>...
use renantalk_motor::Motor;
use std::time::Instant;

fn main() {
    let args: Vec<String> = std::env::args().skip(1).collect();
    let [modelo, vad, vocabulario, arquivos @ ..] = args.as_slice() else {
        panic!("uso: medir <modelo> <vad> <vocabulario ou -> <wav>...")
    };
    let inicio = Instant::now();
    let motor = Motor::carregar(modelo, vad, 2).expect("modelo");
    eprintln!("carga: {:.2} s", inicio.elapsed().as_secs_f32());
    let termos = if vocabulario == "-" {
        String::new()
    } else {
        std::fs::read_to_string(vocabulario).expect("vocabulário")
    };
    let termos: Vec<&str> = termos.lines().filter(|t| !t.trim().is_empty()).collect();
    let (mut audio, inicio) = (0.0, Instant::now());
    for arquivo in arquivos {
        let pcm = ler(&std::fs::read(arquivo).expect("wav"));
        audio += pcm.len() as f32 / 16000.0;
        println!("{arquivo}\t{}", motor.transcrever(&pcm, &termos).expect("transcrição"));
    }
    let gasto = inicio.elapsed().as_secs_f32();
    eprintln!("{audio:.0} s de áudio em {gasto:.1} s ({:.2} s por 10 s)", gasto / audio * 10.0);
}

/// Amostras do bloco `data`, em PCM de 16 bits ou float de 32.
fn ler(wav: &[u8]) -> Vec<i16> {
    let (mut i, mut formato) = (12, 1);
    while i + 8 <= wav.len() {
        let tamanho = u32::from_le_bytes(wav[i + 4..i + 8].try_into().unwrap()) as usize;
        let corpo = &wav[i + 8..(i + 8 + tamanho).min(wav.len())];
        match &wav[i..i + 4] {
            b"fmt " => formato = u16::from_le_bytes([corpo[0], corpo[1]]),
            b"data" if formato == 3 => {
                return corpo
                    .chunks_exact(4)
                    .map(|b| (f32::from_le_bytes(b.try_into().unwrap()) * 32767.0) as i16)
                    .collect()
            }
            b"data" => return corpo.chunks_exact(2).map(|b| i16::from_le_bytes([b[0], b[1]])).collect(),
            _ => {}
        }
        i += 8 + tamanho + tamanho % 2;
    }
    panic!("WAV sem áudio")
}

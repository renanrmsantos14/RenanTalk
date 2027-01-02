//! Prende a linha de execução aos núcleos rápidos do celular: cada passo espera o mais lento, então misturar com os
//! econômicos atrasa. Receita do tinyasr.h.

/// Devolve em quantos núcleos rápidos a linha atual ficou (1 se não der para saber).
pub fn prender() -> usize {
    let capacidades: Vec<u32> = (0..libc::CPU_SETSIZE as usize)
        .map_while(|n| std::fs::read_to_string(format!("/sys/devices/system/cpu/cpu{n}/cpu_capacity")).ok())
        .map(|t| t.trim().parse().unwrap_or(0))
        .collect();
    let maior = capacidades.iter().copied().max().unwrap_or(0);
    if maior == 0 {
        return 1;
    }
    // SAFETY: cpu_set_t é uma máscara de bits simples; zerada é válida, e os índices ficam abaixo de CPU_SETSIZE.
    unsafe {
        let tamanho = std::mem::size_of::<libc::cpu_set_t>();
        let mut rapidos: libc::cpu_set_t = std::mem::zeroed();
        for (n, c) in capacidades.iter().enumerate() {
            if c * 10 >= maior * 9 {
                libc::CPU_SET(n, &mut rapidos);
            }
        }
        // o Android pode negar parte dos núcleos ao app: conta os que ficaram de fato
        let mut valem: libc::cpu_set_t = std::mem::zeroed();
        if libc::sched_setaffinity(0, tamanho, &rapidos) != 0 || libc::sched_getaffinity(0, tamanho, &mut valem) != 0 {
            return 1;
        }
        (0..capacidades.len()).filter(|&n| libc::CPU_ISSET(n, &valem)).count().max(1)
    }
}

//! O que o ditado (Python) manda pela entrada padrão, uma linha por pedido, campos separados por TAB:
//!
//! ```text
//! estado <nome> <inglês 0/1> <botão 0/1> <cor> <tamanho> <topo|embaixo> <microfone> <texto>
//! some
//! volume <1 é voz normal>
//! voz <0/1>
//! ```

#[derive(Clone, Copy, Debug, Default, PartialEq)]
pub enum Estado {
    #[default]
    Parada,
    Gravando,
    Escrevendo,
    Colado,
    SemCampo,
    NaoOuvi,
    Erro,
}

#[derive(Debug, Default, PartialEq)]
pub struct Aviso {
    pub estado: Estado,
    pub ingles: bool,
    pub botao: bool,
    pub cor: String,
    pub tamanho: String,
    pub topo: bool,
    pub microfone: String,
    pub texto: String,
}

#[derive(Debug, PartialEq)]
pub enum Pedido {
    Mostrar(Aviso),
    Sumir,
    Volume(f64),
    /// Há fala no que já foi gravado?
    Voz(bool),
}

pub fn ler(linha: &str) -> Option<Pedido> {
    let c: Vec<&str> = linha.trim_end_matches(['\r', '\n']).split('\t').collect();
    match c[..] {
        ["some"] => Some(Pedido::Sumir),
        ["volume", v] => v.parse().ok().filter(|v: &f64| v.is_finite()).map(Pedido::Volume),
        ["voz", v] => Some(Pedido::Voz(v == "1")),
        ["estado", nome, ingles, botao, cor, tamanho, posicao, microfone, texto] => Some(Pedido::Mostrar(Aviso {
            estado: match nome {
                "rec" => Estado::Gravando,
                "proc" => Estado::Escrevendo,
                "colado" => Estado::Colado,
                "copiar" => Estado::SemCampo,
                "nada" => Estado::NaoOuvi,
                "erro" => Estado::Erro,
                _ => return None,
            },
            ingles: ingles == "1",
            botao: botao == "1",
            cor: cor.into(),
            tamanho: tamanho.into(),
            topo: posicao == "topo",
            microfone: microfone.into(),
            texto: texto.into(),
        })),
        _ => None,
    }
}

#[cfg(test)]
mod testes {
    use super::*;

    #[test]
    fn le_o_que_o_ditado_manda() {
        let lido = ler("estado\tnada\t0\t1\tverde\tgrossa\ttopo\tRealtek\tNão ouvi sua voz\r\n");
        let Some(Pedido::Mostrar(a)) = lido else { panic!("{lido:?}") };
        assert_eq!((a.estado, a.ingles, a.botao, a.topo), (Estado::NaoOuvi, false, true, true));
        assert_eq!((a.cor.as_str(), a.microfone.as_str(), a.texto.as_str()), ("verde", "Realtek", "Não ouvi sua voz"));
        assert_eq!(ler("volume\t0.25\n"), Some(Pedido::Volume(0.25)));
        assert_eq!(ler("voz\t0"), Some(Pedido::Voz(false)));
        assert_eq!(ler("some\n"), Some(Pedido::Sumir));
    }

    /// As mesmas linhas que tests/test_barra.py exige do ditado: mudar o formato num lado só quebra um dos dois.
    #[test]
    fn entende_tudo_que_o_ditado_manda() {
        for l in include_str!("../linhas.txt").lines() {
            assert!(ler(l).is_some(), "{l}");
        }
    }

    #[test]
    fn linha_estragada_nao_derruba() {
        for l in ["", "volume\tnan", "volume\tx", "estado\trec", "estado\toutro\t0\t0\ta\tb\tc\td\te"] {
            assert_eq!(ler(l), None, "{l}");
        }
    }
}

//! O que o ditado (Python) manda pela entrada padrão, uma linha por pedido, campos separados por TAB:
//!
//! ```text
//! estado <nome> <inglês 0/1> <botão 0/1> <cor> <tamanho> <topo|embaixo> <microfone> <texto>
//! some
//! volume <1 é voz normal>
//! voz <0/1>
//! vai <x> <y>
//! ```
//!
//! `vai` leva a barra até esse ponto da tela (pixels; o centro do ícone na bandeja), onde ela some.
//! O clique num botão responde na saída padrão com a palavra de `Acao::saida`.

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
    /// O celular pede para ser o microfone do PC.
    Pergunta,
    /// O PC pediu e o celular ainda não respondeu.
    Espera,
    Recado,
}

/// O que um botão da barra pede ao ditado.
#[derive(Clone, Copy, Debug, PartialEq)]
pub enum Acao {
    Reanalisar,
    Copiar,
    Recusar,
    Permitir,
    Cancelar,
}

impl Acao {
    pub fn rotulo(self) -> &'static str {
        match self {
            Acao::Reanalisar => "Reanalisar",
            Acao::Copiar => "Copiar",
            Acao::Recusar => "Recusar",
            Acao::Permitir => "Permitir",
            Acao::Cancelar => "Cancelar",
        }
    }

    pub fn saida(self) -> &'static str {
        match self {
            Acao::Reanalisar => "reanalisar\n",
            Acao::Copiar => "copiar\n",
            Acao::Recusar => "recusar\n",
            Acao::Permitir => "permitir\n",
            Acao::Cancelar => "cancelar\n",
        }
    }

    /// Botão que não é a ação principal: sem a cor da voz.
    pub fn neutra(self) -> bool {
        matches!(self, Acao::Recusar | Acao::Cancelar)
    }
}

impl Estado {
    /// Os botões do estado, da esquerda para a direita.
    pub fn acoes(self) -> &'static [Acao] {
        match self {
            Estado::SemCampo => &[Acao::Copiar],
            Estado::NaoOuvi => &[Acao::Reanalisar],
            Estado::Pergunta => &[Acao::Recusar, Acao::Permitir],
            Estado::Espera => &[Acao::Cancelar],
            _ => &[],
        }
    }

    /// Pergunta e espera não existem sem os botões: o campo <botão> não conta.
    fn sempre_com_botao(self) -> bool {
        matches!(self, Estado::Pergunta | Estado::Espera)
    }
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
    /// Encolher até este ponto da tela e sumir.
    Ir(i32, i32),
}

pub fn ler(linha: &str) -> Option<Pedido> {
    let c: Vec<&str> = linha.trim_end_matches(['\r', '\n']).split('\t').collect();
    match c[..] {
        ["some"] => Some(Pedido::Sumir),
        ["volume", v] => v.parse().ok().filter(|v: &f64| v.is_finite()).map(Pedido::Volume),
        ["voz", v] => Some(Pedido::Voz(v == "1")),
        ["vai", x, y] => Some(Pedido::Ir(x.parse().ok()?, y.parse().ok()?)),
        ["estado", nome, ingles, botao, cor, tamanho, posicao, microfone, texto] => {
            let estado = match nome {
                "rec" => Estado::Gravando,
                "proc" => Estado::Escrevendo,
                "colado" => Estado::Colado,
                "copiar" => Estado::SemCampo,
                "nada" => Estado::NaoOuvi,
                "erro" => Estado::Erro,
                "pergunta" => Estado::Pergunta,
                "espera" => Estado::Espera,
                "recado" => Estado::Recado,
                _ => return None,
            };
            Some(Pedido::Mostrar(Aviso {
                estado,
                ingles: ingles == "1",
                botao: botao == "1" || estado.sempre_com_botao(),
                cor: cor.into(),
                tamanho: tamanho.into(),
                topo: posicao == "topo",
                microfone: microfone.into(),
                texto: texto.into(),
            }))
        }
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

    #[test]
    fn le_os_pedidos_de_microfone() {
        let casos = [
            ("pergunta", Estado::Pergunta, &["recusar\n", "permitir\n"][..]),
            ("espera", Estado::Espera, &["cancelar\n"]),
            ("recado", Estado::Recado, &[]),
        ];
        for (nome, estado, saidas) in casos {
            let lido = ler(&format!("estado\t{nome}\t0\t0\tazul\tmedia\tembaixo\tMicrofone\tTexto pronto\n"));
            let Some(Pedido::Mostrar(a)) = lido else { panic!("{lido:?}") };
            assert_eq!((a.estado, a.texto.as_str()), (estado, "Texto pronto"));
            assert_eq!(a.botao, !saidas.is_empty(), "{nome}: o botão vem do estado, não do campo");
            assert_eq!(a.estado.acoes().iter().map(|a| a.saida()).collect::<Vec<_>>(), saidas);
        }
        assert_eq!(ler("vai\t1820\t1056\r\n"), Some(Pedido::Ir(1820, 1056)));
        assert_eq!(ler("vai\t-40\t-900"), Some(Pedido::Ir(-40, -900)), "monitor à esquerda ou acima do principal");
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
        for l in ["", "volume\tnan", "volume\tx", "estado\trec", "vai", "vai\t10", "vai\t10\tx", "vai\t1\t2\t3", "estado\toutro\t0\t0\ta\tb\tc\td\te"] {
            assert_eq!(ler(l), None, "{l}");
        }
    }
}

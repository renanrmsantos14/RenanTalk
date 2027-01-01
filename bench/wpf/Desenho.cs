// O desenho da barra gravando, em um DrawingContext. Pincéis, canetas, sombra e glifos são criados uma vez e congelados.
using System.Globalization;
using System.IO;
using System.Windows;
using System.Windows.Media;
using System.Windows.Media.Imaging;
using static BarraWpf.Contas;

namespace BarraWpf;

sealed class Desenho
{
    const uint Texto = 0xF5F6F8, Apagado = 0x9EA3AD;

    sealed class Fonte(string arquivo, double px)
    {
        readonly GlyphTypeface face = new(new Uri(Path.Combine(AppContext.BaseDirectory, "fontes", arquivo)));
        readonly Dictionary<string, (GlyphRun? Run, double Larga)> feitos = [];
        float ppd = 1;

        public void Escala(double pixelsPorDip)
        {
            if (ppd == (float)pixelsPorDip) return;
            ppd = (float)pixelsPorDip;
            feitos.Clear();
        }

        /// O texto com a ponta esquerda em x = 0 e o meio da linha em y = 0.
        public (GlyphRun? Run, double Larga) Texto(string texto)
        {
            if (feitos.TryGetValue(texto, out var feito)) return feito;
            var glifos = new List<ushort>(texto.Length);
            var passos = new List<double>(texto.Length);
            foreach (var letra in texto.EnumerateRunes())
            {
                face.CharacterToGlyphMap.TryGetValue(letra.Value, out var g);
                glifos.Add(g);
                passos.Add(face.AdvanceWidths[g] * px);
            }
            GlyphRun? run = null;
            if (glifos.Count > 0)
            {
                var base0 = new Point(0, (face.Baseline - face.Height / 2) * px);
                run = new GlyphRun(face, 0, false, px, ppd, glifos, base0, passos, null, null, null, null, null, null);
            }
            return feitos[texto] = (run, passos.Sum());
        }
    }

    readonly Fonte nomeFonte = new("manrope_medium.ttf", 13);
    readonly Fonte tempoFonte = new("manrope_semibold.ttf", 15);
    readonly Dictionary<uint, Brush> pinceis = [];
    readonly Brush fundo;
    readonly Pen fio;
    ImageSource[] sombra = [];
    double sombraEscala;

    public Desenho()
    {
        fundo = Congelar(new LinearGradientBrush(Cor(0x25272D, 1), Cor(0x141519, 1), 90));
        var luz = Congelar(new LinearGradientBrush(Cor(0xFFFFFF, 0.22), Cor(0xFFFFFF, 0.22 * 0.27), 90));
        fio = Congelar(new Pen(luz, 1));
    }

    static T Congelar<T>(T coisa) where T : Freezable
    {
        coisa.Freeze();
        return coisa;
    }

    static Color Cor(uint rgb, double alfa) =>
        Color.FromArgb((byte)Math.Round(255 * Math.Clamp(alfa, 0, 1)), (byte)(rgb >> 16), (byte)(rgb >> 8), (byte)rgb);

    /// Um pincel congelado por cor e por um de 64 níveis de alfa.
    Brush Pincel(uint rgb, double alfa)
    {
        var nivel = (uint)Math.Round(Math.Clamp(alfa, 0, 1) * 63);
        var chave = rgb | nivel << 24;
        if (!pinceis.TryGetValue(chave, out var p))
            pinceis[chave] = p = Congelar(new SolidColorBrush(Cor(rgb, nivel / 63.0)));
        return p;
    }

    public void Escala(double pixelsPorDip, double tamanho)
    {
        nomeFonte.Escala(pixelsPorDip);
        tempoFonte.Escala(pixelsPorDip);
        var k = pixelsPorDip * tamanho;
        if (sombraEscala == k) return;
        sombraEscala = k;
        sombra = FazerSombra(k);
    }

    // sombra de uma cápsula curta, cortada em três: ponta esquerda, uma coluna do meio (esticada) e ponta direita
    const double Curta = 66, Meia = Sombra + Curta / 2;

    static ImageSource[] FazerSombra(double k)
    {
        int w = (int)Math.Round(2 * Meia * k), h = (int)Math.Round((Altura + 2 * Sombra) * k);
        var px = new byte[w * h * 4];
        double r = Altura / 2, reto = Curta / 2 - r;
        for (var y = 0; y < h; y++)
            for (var x = 0; x < w; x++)
            {
                double qx = Math.Max(Math.Abs((x + 0.5) / k - w / k / 2) - reto, 0);
                double dy = (y + 0.5) / k - h / k / 2 - 4;
                var d = Math.Sqrt(qx * qx + dy * dy) - r;
                var a = 0.38 * Math.Pow(Math.Clamp(0.5 - d / 14, 0, 1), 2);
                px[(y * w + x) * 4 + 3] = (byte)(a * 255);
            }
        var toda = Congelar(BitmapSource.Create(w, h, 96, 96, PixelFormats.Bgra32, null, px, w * 4));
        var m = w / 2;
        return
        [
            Congelar(new CroppedBitmap(toda, new Int32Rect(0, 0, m, h))),
            Congelar(new CroppedBitmap(toda, new Int32Rect(m, 0, 1, h))),
            Congelar(new CroppedBitmap(toda, new Int32Rect(m, 0, w - m, h))),
        ];
    }

    void Escrever(DrawingContext dc, Fonte fonte, string texto, double x, double y, uint rgb, double alfa)
    {
        var run = fonte.Texto(texto).Run;
        if (run is null) return;
        var t = new TranslateTransform(x, y);
        t.Freeze();
        dc.PushTransform(t);
        dc.DrawGlyphRun(Pincel(rgb, alfa), run);
        dc.Pop();
    }

    public string Caber(string texto, double largura)
    {
        if (nomeFonte.Texto(texto).Larga <= largura) return texto;
        var corte = texto;
        while (true)
        {
            var tentativa = corte.TrimEnd() + "…";
            if (corte.Length == 0 || nomeFonte.Texto(tentativa).Larga <= largura) return tentativa;
            corte = corte[..^1];
        }
    }

    /// Um quadro: `t` conta do começo do estado, `agora` é o relógio do programa.
    public void Quadro(DrawingContext dc, Cena c, double t, double agora)
    {
        const double meio = Sombra + Altura / 2;
        var x0 = Sombra + LarguraMax / 2 - c.Larga / 2;
        Corpo(dc, x0, c.Larga);

        var tempo = Tempo(dc, c, x0, meio, t, agora);
        double esq = FitaEsq, dir = c.Larga - tempo - 12;
        Nome(dc, c, x0 + Margem, meio, t);

        c.Gravacao.Ouvir(Nivel(c.Volume * 2500)); // o ditado manda rms / 2500
        c.Volume = 0;
        c.Gravacao.Avancar(t);
        var barras = c.Gravacao.Barras;
        for (var i = barras.Count - 1; i >= 0; i--)
        {
            var idade = t * PorSegundo - i - 1;
            var x = dir - idade * Passo;
            if (x < esq) break;
            if (x <= 8 || x >= c.Larga - 8) continue;
            var u = Math.Min((x - esq) / (dir - esq), 1);
            var nasce = c.Calmo ? 1 : Math.Clamp(idade / 3.2, 0, 1);
            var pulo = (1 - Math.Pow(1 - nasce, 3)) * (1 + 0.25 * Math.Sin(nasce * Math.PI));
            var altura = Math.Max(4 + barras[i] * 24 * pulo, Grossura);
            var alfa = Math.Min(u * 4, 1) * Math.Min(nasce * 2, 1);
            // 128 degraus de cor: poucos pincéis e nenhuma diferença visível
            var cor = Mistura(c.Cores.De, c.Cores.Ate, Math.Round(u * 127) / 127);
            var area = new Rect(x0 + x - Grossura / 2, meio - altura / 2, Grossura, altura);
            dc.DrawRoundedRectangle(Pincel(cor, alfa), null, area, Grossura / 2, Grossura / 2);
        }
    }

    void Corpo(DrawingContext dc, double x0, double larga)
    {
        const double alto = Altura + 2 * Sombra, ponta = Meia;
        var esq = x0 - Sombra;
        var dir = x0 + larga + Sombra;
        dc.DrawImage(sombra[0], new Rect(esq, 0, ponta, alto));
        dc.DrawImage(sombra[1], new Rect(esq + ponta, 0, Math.Max(dir - esq - 2 * ponta, 0), alto));
        dc.DrawImage(sombra[2], new Rect(dir - ponta, 0, ponta, alto));
        dc.DrawRoundedRectangle(fundo, null, new Rect(x0, Sombra, larga, Altura), Altura / 2, Altura / 2);
        dc.DrawRoundedRectangle(null, fio, new Rect(x0 + 0.5, Sombra + 0.5, larga - 1, Altura - 1), Altura / 2 - 0.5, Altura / 2 - 0.5);
    }

    /// O nome do microfone entra letra por letra, de baixo para cima; depois é desenhado inteiro.
    void Nome(DrawingContext dc, Cena c, double x, double meio, double t)
    {
        var texto = c.Nome;
        if (c.Calmo || t > LetraS + texto.Length * EntreLetrasS)
        {
            Escrever(dc, nomeFonte, texto, x, meio, Apagado, 1);
            return;
        }
        var i = 0;
        var antes = 0.0;
        foreach (var rune in texto.EnumerateRunes())
        {
            var letra = rune.ToString();
            var p = Curva((t - i++ * EntreLetrasS) / LetraS);
            if (p > 0) Escrever(dc, nomeFonte, letra, x + antes, meio + (1 - p) * 9, Apagado, p);
            antes += nomeFonte.Texto(letra).Larga;
        }
    }

    /// Escreve o tempo na direita (dígito novo sobe, o antigo sai por cima) e devolve o espaço que ele tomou.
    double Tempo(DrawingContext dc, Cena c, double x0, double meio, double t, double agora)
    {
        var s = (long)Math.Max(t, 0);
        c.Acertar(string.Create(CultureInfo.InvariantCulture, $"{s / 60}:{s % 60:00}"), s, agora);
        var passo = 0.0;
        foreach (var d in Digitos) passo = Math.Max(passo, tempoFonte.Texto(d).Larga);
        var pontos = tempoFonte.Texto(":").Larga;
        var x = c.Larga - Margem;
        for (var i = c.Relogio.Count - 1; i >= 0; i--)
        {
            var d = c.Relogio[i];
            var casa = d.Novo == ":" ? pontos : passo;
            x -= casa;
            var p = c.Calmo ? 1 : Curva((agora - d.Mudou) / DigitoS);
            if (p > 0) Letra(d.Novo, p, (1 - p) * 13);
            if (p < 1) Letra(d.Antes, 1 - p, -p * 13);
            void Letra(string letra, double alfa, double desce) =>
                Escrever(dc, tempoFonte, letra, x0 + x + (casa - tempoFonte.Texto(letra).Larga) / 2, meio + desce, Texto, alfa);
        }
        return c.Larga - x;
    }

    static readonly string[] Digitos = ["0", "1", "2", "3", "4", "5", "6", "7", "8", "9"];
}

record struct Digito(string Novo, string Antes, double Mudou);

/// O que está sendo mostrado.
sealed class Cena
{
    public (uint De, uint Ate) Cores = Contas.Cores("");
    public string Nome = "";
    public bool Calmo;
    public double Larga, Volume;
    public Gravacao Gravacao = new();
    public readonly List<Digito> Relogio = [];
    long segundo = -1;

    public void Recomecar()
    {
        Gravacao = new();
        Relogio.Clear();
        segundo = -1;
        Volume = 0;
    }

    public void Acertar(string novo, long s, double agora)
    {
        if (s == segundo) return;
        segundo = s;
        if (novo.Length != Relogio.Count)
        {
            Relogio.Clear();
            foreach (var l in novo) Relogio.Add(new(l.ToString(), l.ToString(), double.NegativeInfinity));
            return;
        }
        for (var i = 0; i < novo.Length; i++)
        {
            var l = novo[i].ToString();
            if (Relogio[i].Novo != l) Relogio[i] = new(l, Relogio[i].Novo, agora);
        }
    }
}

/// As barras da voz: uma a cada 1/15 s, com o maior volume desse pedaço.
sealed class Gravacao
{
    public readonly List<double> Barras = [];
    double pico;

    public void Ouvir(double v) => pico = Math.Max(pico, v);

    public void Avancar(double t)
    {
        var devidas = (int)(Math.Max(t, 0) * Contas.PorSegundo);
        if (devidas <= Barras.Count) return;
        while (Barras.Count < devidas) Barras.Add(pico);
        pico = 0;
    }
}

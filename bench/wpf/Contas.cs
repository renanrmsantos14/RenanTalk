// Medidas e contas da barra (as mesmas de barra/src/contas.rs), só o estado "gravando". Medidas em px a 96 dpi.
namespace BarraWpf;

static class Contas
{
    public const double Altura = 46, Largura = 320, LarguraMax = 470, Margem = 19, FitaEsq = 84, Grossura = 3;
    public const double Passo = 5.5, PorSegundo = 15, LetraS = 0.34, EntreLetrasS = 0.016, DigitoS = 0.42;
    public const double Sombra = 22, Distancia = 12, EntradaS = 0.22, SaidaS = 0.18, Sobe = 10;

    public static (uint De, uint Ate) Cores(string nome) => nome switch
    {
        "verde" => (0x2BC4D9u, 0x5BE79Au),
        "roxo" => (0xFF7AC6u, 0xA78BFAu),
        "ambar" => (0xFF7A6Bu, 0xF5B94Au),
        _ => (0xA37AFFu, 0x66BFFFu),
    };

    public static double Tamanho(string nome) => nome switch { "fina" => 0.85, "grossa" => 1.25, _ => 1.0 };

    public static double Curva(double p) => 1 - Math.Pow(1 - Math.Clamp(p, 0, 1), 4);

    public static uint Mistura(uint a, uint b, double p)
    {
        uint r = 0;
        for (var d = 0; d <= 16; d += 8)
        {
            double x = a >> d & 255, y = b >> d & 255;
            r |= (uint)Math.Round(x + (y - x) * p) << d;
        }
        return r;
    }

    public static (double Valor, double Veloc) Mola(double valor, double veloc, double alvo, double dt)
    {
        dt = Math.Clamp(dt, 0, 0.05) / 8;
        for (var i = 0; i < 8; i++)
        {
            veloc += ((alvo - valor) * 260 - veloc * 23) * dt;
            valor += veloc * dt;
        }
        return (valor, veloc);
    }

    public static double Nivel(double rms) =>
        Math.Pow(Math.Clamp((20 * Math.Log10(Math.Max(rms, 1)) - 18) / 50, 0, 1), 1.5);
}

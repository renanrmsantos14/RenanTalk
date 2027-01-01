// Protótipo WPF da barra do ditado, só o estado "gravando". Protocolo: ver barra/src/pedido.rs.
using System.Diagnostics;
using System.Globalization;
using System.IO;
using System.Runtime.InteropServices;
using System.Text;
using System.Windows;
using System.Windows.Interop;
using System.Windows.Media;
using System.Windows.Threading;
using static BarraWpf.Contas;

namespace BarraWpf;

static class Program
{
    [STAThread]
    static void Main()
    {
        var app = new Application { ShutdownMode = ShutdownMode.OnExplicitShutdown };
        var barra = new Barra();
        barra.Escutar();
        app.Run();
    }
}

/// Hospeda o DrawingVisual.
sealed class Palco : FrameworkElement
{
    public readonly DrawingVisual Visual = new();

    public Palco()
    {
        RenderOptions.SetBitmapScalingMode(Visual, BitmapScalingMode.NearestNeighbor); // a única imagem é a sombra
        AddVisualChild(Visual);
    }

    protected override int VisualChildrenCount => 1;
    protected override Visual GetVisualChild(int index) => Visual;
}

sealed partial class Barra : Window
{
    const int GWL_EXSTYLE = -20;
    const long WS_EX_TRANSPARENT = 0x20, WS_EX_TOOLWINDOW = 0x80, WS_EX_NOACTIVATE = 0x08000000;

    [LibraryImport("user32.dll", EntryPoint = "GetWindowLongPtrW")]
    private static partial nint GetWindowLongPtr(nint h, int indice);
    [LibraryImport("user32.dll", EntryPoint = "SetWindowLongPtrW")]
    private static partial nint SetWindowLongPtr(nint h, int indice, nint valor);
    [DllImport("user32.dll")]
    static extern bool SetWindowPos(nint h, nint depois, int x, int y, int cx, int cy, uint flags);

    readonly Palco palco = new();
    readonly Desenho desenho = new();
    readonly Cena cena = new();
    readonly Stopwatch relogio = Stopwatch.StartNew();
    readonly StreamWriter saida = new(Console.OpenStandardOutput(), new UTF8Encoding(false)) { NewLine = "\n", AutoFlush = true };
    readonly List<double> custos = [], intervalos = [];
    readonly nint hwnd;

    bool visivel;
    int pronto; // 1: falta desenhar o primeiro quadro do estado; 2: desenhado, avisa no próximo
    double t0, nascida, anterior, veloc, topoEm, tamanho = 1;
    double? saindo;
    TimeSpan renderizado = TimeSpan.MinValue;
    long quadroAnterior;

    public Barra()
    {
        WindowStyle = WindowStyle.None;
        ResizeMode = ResizeMode.NoResize;
        AllowsTransparency = true;
        Background = Brushes.Transparent;
        ShowInTaskbar = false;
        ShowActivated = false;
        Topmost = true;
        Focusable = false;
        IsHitTestVisible = false;
        Content = palco;
        hwnd = new WindowInteropHelper(this).EnsureHandle();
        var estilo = GetWindowLongPtr(hwnd, GWL_EXSTYLE);
        SetWindowLongPtr(hwnd, GWL_EXSTYLE, (nint)(estilo | WS_EX_NOACTIVATE | WS_EX_TRANSPARENT | WS_EX_TOOLWINDOW));
    }

    double Agora => relogio.Elapsed.TotalSeconds;

    /// Lê os pedidos numa thread e os entrega à thread da UI. A entrada acabou: conta e sai.
    public void Escutar()
    {
        new Thread(() =>
        {
            using var entrada = new StreamReader(Console.OpenStandardInput(), Encoding.UTF8);
            while (entrada.ReadLine() is { } linha)
                Dispatcher.BeginInvoke(() => Receber(linha));
            Dispatcher.BeginInvoke(DispatcherPriority.Background, () =>
            {
                Contar();
                Application.Current.Shutdown(0);
            });
        })
        { IsBackground = true }.Start();
    }

    void Receber(string linha)
    {
        var c = linha.TrimEnd('\r', '\n').Split('\t');
        if (c is ["some"])
        {
            if (visivel) saindo ??= Agora;
        }
        else if (c is ["volume", var v])
        {
            if (double.TryParse(v, NumberStyles.Float, CultureInfo.InvariantCulture, out var n) && double.IsFinite(n))
                cena.Volume = Math.Max(cena.Volume, n);
        }
        else if (c is ["estado", "rec", _, _, var cor, var grossura, var posicao, var microfone, _])
            Mostrar(cor, grossura, posicao == "topo", microfone);
    }

    void Mostrar(string cor, string grossura, bool topo, string microfone)
    {
        var agora = Agora;
        cena.Calmo = !SystemParameters.ClientAreaAnimation;
        cena.Cores = Cores(cor);
        cena.Recomecar();
        tamanho = Tamanho(grossura);

        Width = (LarguraMax + 2 * Sombra) * tamanho;
        Height = (Altura + 2 * Sombra) * tamanho;
        var area = SystemParameters.WorkArea; // monitor principal
        var fora = (Distancia - Sombra) * tamanho;
        Left = (area.Left + area.Right - Width) / 2;
        Top = topo ? area.Top + fora : area.Bottom - Height - fora;

        desenho.Escala(VisualTreeHelper.GetDpi(this).PixelsPerDip, tamanho);
        cena.Nome = desenho.Caber(microfone, FitaEsq - Margem - 4);
        (t0, saindo, pronto) = (agora, null, 1);
        if (visivel) return;

        (visivel, nascida, anterior, veloc, topoEm) = (true, agora, agora, 0, agora);
        cena.Larga = Largura * 0.8;
        palco.Visual.Opacity = 0;
        CompositionTarget.Rendering += Quadro; // só enquanto visível
        Show();
    }

    void Esconder()
    {
        CompositionTarget.Rendering -= Quadro;
        palco.Visual.Opacity = 0;
        Hide();
        (visivel, saindo, quadroAnterior, pronto) = (false, null, 0, 0);
    }

    void Quadro(object? _, EventArgs e)
    {
        // o evento pode vir mais de uma vez no mesmo quadro
        var quando = ((RenderingEventArgs)e).RenderingTime;
        if (quando == renderizado) return;
        renderizado = quando;

        var inicio = Stopwatch.GetTimestamp();
        if (pronto == 2)
        {
            saida.WriteLine("pronto");
            pronto = 0;
        }
        var agora = Agora;
        var dt = agora - anterior;
        anterior = agora;
        var chega = cena.Calmo ? 1 : Curva((agora - nascida) / EntradaS);
        var fica = saindo is { } s ? (cena.Calmo ? 0 : 1 - (agora - s) / SaidaS) : 1;
        if (fica <= 0)
        {
            Esconder();
            return;
        }
        (cena.Larga, veloc) = cena.Calmo ? (Largura, 0) : Mola(cena.Larga, veloc, Largura, dt);

        using (var dc = palco.Visual.RenderOpen())
        {
            var escala = new MatrixTransform(tamanho, 0, 0, tamanho, 0, (1 - chega) * Sobe * tamanho);
            escala.Freeze();
            dc.PushTransform(escala);
            desenho.Quadro(dc, cena, agora - t0, agora);
            dc.Pop();
        }
        palco.Visual.Opacity = Math.Clamp(chega * fica, 0, 1);
        if (pronto == 1) pronto = 2;

        // a barra de tarefas também é "sempre no topo": reafirma
        if (agora - topoEm > 0.25)
        {
            topoEm = agora;
            SetWindowPos(hwnd, -1, 0, 0, 0, 0, 0x0010 | 0x0002 | 0x0001);
        }

        if (quadroAnterior != 0) intervalos.Add(Stopwatch.GetElapsedTime(quadroAnterior, inicio).TotalMilliseconds);
        quadroAnterior = inicio;
        // roda depois que a thread da UI entregou o quadro à thread de composição (prioridade abaixo de Render)
        Dispatcher.BeginInvoke(DispatcherPriority.Loaded, () => custos.Add(Stopwatch.GetElapsedTime(inicio).TotalMilliseconds));
    }

    void Contar()
    {
        static string P99(List<double> v, string formato)
        {
            if (v.Count == 0) return "?";
            v.Sort();
            return v[v.Count * 99 / 100].ToString(formato, CultureInfo.InvariantCulture);
        }
        var i = CultureInfo.InvariantCulture;
        var medio = custos.Count == 0 ? "?" : custos.Average().ToString("0.00", i);
        var fps = intervalos.Count == 0 ? "?" : (intervalos.Count * 1000 / intervalos.Sum()).ToString("0", i);
        saida.WriteLine($"medida: {custos.Count} quadros, {fps} fps, custo médio {medio} ms, " +
                        $"p99 {P99(custos, "0.00")} ms, intervalo p99 {P99(intervalos, "0.0")} ms");
    }
}

"""Gera app/icones/renantalk-vivo.ico: o ícone do app com a bolinha de "celular ao vivo". Rode depois de gerar_icones.py."""
import os

from PIL import Image, ImageDraw

ICONES = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "app", "icones")
TAMANHOS = (16, 20, 24, 32, 40, 48, 64)
VERDE = (0x4A, 0xDE, 0x80, 255)


def quadro(base: Image.Image, t: int) -> Image.Image:
    k = 8  # desenha grande e reduz, para a borda sair lisa
    img = base.resize((t, t), Image.LANCZOS)
    raio = t * 0.25
    c = t - raio
    for r, cor in ((raio + max(1, t / 14), None), (raio, VERDE)):  # primeiro o vão transparente: vale em barra clara e escura
        m = Image.new("L", (t * k, t * k), 0)
        ImageDraw.Draw(m).ellipse([(c - r) * k, (c - r) * k, (c + r) * k - 1, (c + r) * k - 1], fill=255)
        m = m.resize((t, t), Image.LANCZOS)
        img = Image.composite(Image.new("RGBA", (t, t), cor or (0, 0, 0, 0)), img, m)
    return img


if __name__ == "__main__":
    base = Image.open(os.path.join(ICONES, "renantalk.png")).convert("RGBA")
    quadros = [quadro(base, t) for t in TAMANHOS]
    quadros[-1].save(os.path.join(ICONES, "renantalk-vivo.ico"), sizes=[(t, t) for t in TAMANHOS], append_images=quadros[:-1],
                     bitmap_format="bmp")

import os
import re
import unittest

UI = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "app", "ui", "index.html")
# rolam por dentro (lista própria): podem trocar o overflow da seção
ROLAM_POR_DENTRO = {"hist"}


class Abas(unittest.TestCase):
    def test_toda_aba_rola(self):
        """`main` tem overflow:hidden: seção sem rolagem fica cortada (aconteceu 2x com as abas)."""
        with open(UI, encoding="utf-8") as f:
            html = f.read()
        secoes = set(re.findall(r'<section[^>]*\bclass="pane\b[^>]*\bid="(\w+)"', html))
        base = re.search(r"^\.pane\{([^}]*)\}", html, re.M)
        self.assertTrue(secoes and base, "formato do index.html mudou: ajuste este teste")
        self.assertIn("overflow:auto", base.group(1))
        css = re.search(r"<style>(.*?)</style>", html, re.S).group(1)
        regras = re.findall(r"([^{}]*)\{([^{}]*overflow(?:-y)?:(?:hidden|visible|clip)[^{}]*)\}", css)
        cortadas = {s for s in secoes for seletor, _ in regras if re.search(rf"#{s}(\.\w+|:\w+)*\s*(,|$)", seletor)}
        self.assertEqual(cortadas - ROLAM_POR_DENTRO, set(),
                         "seção sem rolagem: tire o overflow dela ou inclua em ROLAM_POR_DENTRO")


if __name__ == "__main__":
    unittest.main()

import collections
import os
import re
import unittest
import urllib.parse
import xml.dom.minidom

RAIZ = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
UI = os.path.join(RAIZ, "app", "ui", "index.html")
RUST = os.path.join(RAIZ, "config", "src", "main.rs")
# nomes de aba que o ditado, atalhos antigos e a skill passam para a janela
NOMES_ANTIGOS = {"inicio", "hist", "voc", "sub", "esc", "som", "apar", "cel", "key", "sob"}


def ler(caminho):
    with open(caminho, encoding="utf-8") as f:
        return f.read()


HTML = ler(UI)
# só a marcação: sem o <style> e o <script>
MARCACAO = re.sub(r"<(style|script)>.*?</\1>", "", HTML, flags=re.S)
SECOES = set(re.findall(r'<section[^>]*\bclass="pane\b[^>]*\bid="(\w+)"', MARCACAO))


def bloco(padrao):
    achado = re.search(padrao, HTML, re.S)
    assert achado, f"formato do index.html mudou ({padrao}): ajuste este teste"
    return achado.group(1)


class Abas(unittest.TestCase):
    def test_toda_aba_rola(self):
        """`main` tem overflow:hidden: seção sem rolagem fica cortada (aconteceu 2x com as abas)."""
        base = re.search(r"^\.pane\{([^}]*)\}", HTML, re.M)
        self.assertTrue(SECOES and base, "formato do index.html mudou: ajuste este teste")
        self.assertIn("overflow:auto", base.group(1))
        css = bloco(r"<style>(.*?)</style>")
        regras = re.findall(r"([^{}]*)\{([^{}]*overflow(?:-y)?:(?:hidden|visible|clip)[^{}]*)\}", css)
        cortadas = {s for s in SECOES for seletor, _ in regras if re.search(rf"#{s}(\.\w+|:\w+)*\s*(,|$)", seletor)}
        self.assertEqual(cortadas, set(), "seção sem rolagem: tire o overflow dela")

    def test_todo_botao_do_trilho_tem_secao(self):
        botoes = re.findall(r'<button[^>]*\bdata-p="(\w+)"', MARCACAO)
        self.assertTrue(botoes, "formato do trilho mudou: ajuste este teste")
        self.assertEqual(set(botoes), SECOES)

    def test_todo_nome_antigo_de_aba_tem_destino(self):
        rotas = {nome: re.findall(r"'([\w-]+)'", destino)
                 for nome, destino in re.findall(r"(\w+): \[([^\]]*)\]", bloco(r"const ROTAS = \{(.*?)\};"))}
        self.assertEqual(NOMES_ANTIGOS - set(rotas), set(), "nome antigo de aba fora de ROTAS")
        for nome, (secao, *grupo) in rotas.items():
            with self.subTest(nome=nome):
                self.assertIn(secao, SECOES)
                if grupo:
                    dentro = re.search(rf'<section[^>]*\bid="{secao}">(.*?)</section>', MARCACAO, re.S).group(1)
                    self.assertIn(f'id="{grupo[0]}"', dentro, "grupo não existe nessa seção")

    def test_todo_comando_existe_no_rust(self):
        comandos = set(re.findall(r"\w+: '(\w+)'", bloco(r"const COMANDOS = \{(.*?)\};")))
        rust = ler(RUST)
        definidos = set(re.findall(r"#\[tauri::command\]\s*(?:pub )?(?:async )?fn (\w+)", rust))
        registrados = set(re.findall(r"\w+", re.search(r"generate_handler!\[(.*?)\]", rust, re.S).group(1)))
        self.assertTrue(comandos and definidos, "formato mudou: ajuste este teste")
        self.assertEqual(comandos - (definidos & registrados), set(), "a tela chama comando que o Rust não tem")

    def test_nenhum_id_repetido(self):
        ids = collections.Counter(re.findall(r'\sid="([\w-]+)"', MARCACAO))
        self.assertEqual([i for i, n in ids.items() if n > 1], [])


class Favicon(unittest.TestCase):
    def test_quebra_de_linha_nao_corta_o_desenho(self):
        """O Chromium troca a quebra de linha do href por %0A: no meio de um %XX, o SVG deixa de abrir."""
        href = bloco(r'<link rel="icon" href="data:image/svg\+xml,([^"]*)"')
        xml.dom.minidom.parseString(urllib.parse.unquote(href.replace("\n", "%0A")))


if __name__ == "__main__":
    unittest.main()

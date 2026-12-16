"""Microfone do celular (app/microfone.py): pacotes, confirmação, fila, pareamento e envio UDP local."""
import importlib.util
import os
import socket
import struct
import sys
import tempfile
import time
import unittest
from unittest import mock

TMP = tempfile.mkdtemp()
os.environ["XDG_CONFIG_HOME"] = os.environ["APPDATA"] = TMP  # nunca toca na pasta real
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "app"))
import microfone as m  # noqa: E402

TEM_CRYPTO = importlib.util.find_spec("cryptography") is not None
CHAVE = bytes(range(32))
PCM = bytes(range(256)) * 3 + bytes(192)  # 960 bytes


def limpar() -> None:
    for arq in (m.ARQ_CHAVE_MIC, m.ARQ_SESSAO, m.ARQ_ESTADO):
        if os.path.exists(arq):
            os.remove(arq)


class Leve(unittest.TestCase):
    def test_importar_nao_carrega_pesados(self):
        # roda num processo limpo: o import do módulo não pode trazer cryptography nem sounddevice
        import subprocess

        app = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "app")
        codigo = ("import sys; sys.path.insert(0, sys.argv[1]); import microfone; "
                  "print(any(k.split('.')[0] in ('cryptography', 'sounddevice', 'numpy') for k in sys.modules))")
        saida = subprocess.run([sys.executable, "-c", codigo, app], capture_output=True, text=True,
                               env=dict(os.environ), creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        self.assertEqual(saida.stdout.strip(), "False", saida.stderr)

    def test_uri_pareamento(self):
        uri = m.uri_pareamento(47800, CHAVE, ["192.168.0.10", "10.0.0.5"])
        self.assertTrue(uri.startswith("renantalk://mic?h=192.168.0.10,10.0.0.5&p=47800&k="))
        k = uri.split("k=")[1]
        self.assertNotIn("=", k)
        self.assertEqual(m._de_b64(k), CHAVE)

    def test_ips_locais_sem_loopback(self):
        for ip in m.ips_locais():
            self.assertTrue(m.ip_privado(ip), ip)

    def test_uri_so_leva_ipv4_privado(self):
        ips = ["8.8.8.8", "100.64.1.2", "172.32.0.1", "172.31.0.1", "10.1.2.3", "192.168.1.5", "169.254.3.4",
               "127.0.0.1", "lixo"]
        uri = m.uri_pareamento(47800, CHAVE, ips)
        self.assertIn("?h=172.31.0.1,10.1.2.3,192.168.1.5,169.254.3.4&", uri)

    @unittest.skipUnless(importlib.util.find_spec("segno"), "segno não instalado (só Windows)")
    def test_qr_e_svg(self):
        self.assertTrue(m.qr_svg("renantalk://mic?h=10.0.0.1&p=47800&k=x").startswith("data:image/svg+xml"))

    def test_chave_persistida(self):
        limpar()
        c = m.ler_chave()
        self.assertEqual(len(c), 32)
        self.assertEqual(m.ler_chave(), c)
        self.assertNotEqual(m.nova_chave(), c)

    def test_fila_descarta_o_mais_velho(self):
        f = m.Fila()
        for i in range(10):
            f.por(bytes([i]) * 960)
        self.assertEqual(len(f.blocos), m.FILA_MAX)  # ~60 ms
        self.assertEqual(f.tirar(960), bytes([4]) * 960)  # 0..3 saíram

    def test_fila_vazia_toca_silencio(self):
        f = m.Fila()
        f.por(b"\x01" * 100)
        self.assertEqual(f.tirar(960), b"\x01" * 100 + bytes(860))
        self.assertEqual(f.tirar(960), bytes(960))

    def test_pico(self):
        self.assertEqual(m.pico(bytes(960)), 0.0)
        self.assertAlmostEqual(m.pico(struct.pack("<3h", 0, -16384, 8192)), 0.5)
        self.assertEqual(m.pico(struct.pack("<h", -32768)), 1.0)

    def test_saida_para_ouvir_nunca_e_o_cabo(self):
        disp = [{"name": "Fones (Realtek)", "max_output_channels": 2, "hostapi": 1},
                {"name": "CABLE Input (VB-Audio Virtual Cable)", "max_output_channels": 2, "hostapi": 1},
                {"name": "Alto-falantes (USB)", "max_output_channels": 2, "hostapi": 1},
                {"name": "Microfone", "max_output_channels": 0, "hostapi": 1}]
        apis = [{"name": "MME", "default_output_device": 0}, {"name": "Windows WASAPI", "default_output_device": 2}]
        self.assertEqual(m.saidas_reais(disp, apis), [(0, "Fones (Realtek)"), (2, "Alto-falantes (USB)")])
        self.assertEqual(m.saida_padrao("", disp, apis), 2)  # padrão do Windows
        self.assertEqual(m.saida_padrao("Fones (Realtek)", disp, apis), 0)  # a escolhida
        apis[1]["default_output_device"] = 1  # padrão do Windows é o cabo (como nesta máquina): primeira real
        self.assertEqual(m.saida_padrao("", disp, apis), 0)
        self.assertEqual(m.saida_padrao("Sumiu", disp, apis), 0)
        self.assertIsNone(m.saida_padrao("", disp[1:2], apis[:1] + [{"name": "Windows WASAPI", "default_output_device": 0}]))

    def test_achar_vbcable_prefere_wasapi(self):
        hostapis = [{"name": "MME"}, {"name": "Windows WASAPI"}]
        disp = [{"name": "Alto-falantes", "hostapi": 0, "max_output_channels": 2},
                {"name": "CABLE Input (VB-Audio Virtual C", "hostapi": 0, "max_output_channels": 2},
                {"name": "CABLE Output (VB-Audio Virtual Cable)", "hostapi": 1, "max_output_channels": 0},
                {"name": "CABLE Input (VB-Audio Virtual Cable)", "hostapi": 1, "max_output_channels": 2}]
        self.assertEqual(m.achar_vbcable(disp, hostapis), 3)
        self.assertEqual(m.achar_vbcable(disp[:3], hostapis), 1)
        self.assertIsNone(m.achar_vbcable(disp[:1], hostapis))

    def test_ligar_sem_vbcable_nao_abre_porta(self):
        with mock.patch.object(m, "achar_vbcable", return_value=None), mock.patch.object(m.socket, "socket") as s:
            self.assertEqual(m.ligar(), "sem_vbcable")
            s.assert_not_called()
        self.assertIsNone(m._receptor)
        m.desligar()
        self.assertEqual(m.estado()["estado"], "desligado")


@unittest.skipUnless(TEM_CRYPTO, "cryptography não instalado (só Windows)")
class Pacotes(unittest.TestCase):
    def setUp(self):
        limpar()
        self.c = m.Conferidor(CHAVE)

    def test_pacote_valido(self):
        self.assertEqual(self.c.abrir(m.cifrar(CHAVE, 1000, 0, PCM)), PCM)
        self.assertEqual((self.c.sessao, self.c.seq), (1000, 0))

    def test_tag_errada(self):
        p = bytearray(m.cifrar(CHAVE, 1000, 0, PCM))
        p[-1] ^= 1
        self.assertIsNone(self.c.abrir(bytes(p)))
        self.assertIsNone(self.c.abrir(m.cifrar(bytes(32), 1000, 0, PCM)))  # outra chave
        cab = bytearray(m.cifrar(CHAVE, 1000, 0, PCM))
        cab[11] = 9  # seq trocado: o cabeçalho é AAD
        self.assertIsNone(self.c.abrir(bytes(cab)))
        self.assertEqual(self.c.sessao, 0)  # sessão forjada não avança

    def test_repetido(self):
        p = m.cifrar(CHAVE, 1000, 5, PCM)
        self.assertIsNotNone(self.c.abrir(p))
        self.assertIsNone(self.c.abrir(p))
        self.assertIsNone(self.c.abrir(m.cifrar(CHAVE, 1000, 4, PCM)))  # seq menor
        self.assertIsNotNone(self.c.abrir(m.cifrar(CHAVE, 1000, 7, PCM)))  # pulo (perda) vale

    def test_sessao_antiga(self):
        self.assertIsNotNone(self.c.abrir(m.cifrar(CHAVE, 2000, 0, PCM)))
        self.assertIsNone(self.c.abrir(m.cifrar(CHAVE, 1999, 99, PCM)))
        c2 = m.Conferidor(CHAVE, 2000)  # a última aceita vem persistida
        self.assertIsNone(c2.abrir(m.cifrar(CHAVE, 1999, 0, PCM)))
        self.assertIsNotNone(c2.abrir(m.cifrar(CHAVE, 2001, 0, PCM)))

    def test_formato_errado(self):
        self.assertIsNone(self.c.abrir(b"RTM1" + bytes(8)))
        p = bytearray(m.cifrar(CHAVE, 1000, 0, PCM))
        p[:4] = b"XXXX"
        self.assertIsNone(self.c.abrir(bytes(p)))

    def test_vetor_compartilhado_com_o_android(self):
        arq = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "docs", "features", "microfone-pc",
                           "vetor.txt")
        if not os.path.exists(arq):
            self.skipTest("sem vetor.txt")
        with open(arq, encoding="utf-8") as f:
            d = {a: b.strip() for a, b in (l.split("=", 1) for l in f if "=" in l and not l.startswith("#"))}
        chave, pcm = bytes.fromhex(d["chave"]), bytes.fromhex(d["pcm"])
        self.assertEqual(m._b64(chave), d["chave_qr"])
        self.assertEqual(m.cifrar(chave, int(d["sessao"]), int(d["seq"]), pcm).hex(), d["pacote"])
        c = m.Conferidor(chave)
        self.assertEqual(c.abrir(bytes.fromhex(d["pacote"])), pcm)
        self.assertEqual(c.confirmacao().hex(), d["confirmacao"])

    def test_confirmacao(self):
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM

        self.c.abrir(m.cifrar(CHAVE, 1000, 41, PCM))
        ack = self.c.confirmacao()
        self.assertEqual(len(ack), 12 + 16)
        self.assertEqual(ack[:12], b"RTMA" + struct.pack(">II", 1000, 41))
        # o celular confere: GCM de texto vazio, nonce sessão | 1 | seq, AAD = cabeçalho
        self.assertEqual(AESGCM(CHAVE).decrypt(struct.pack(">III", 1000, 1, 41), ack[12:], ack[:12]), b"")


@unittest.skipUnless(TEM_CRYPTO, "cryptography não instalado (só Windows)")
class EnvioLocal(unittest.TestCase):
    """Celular simulado em 127.0.0.1 → receptor real (socket UDP) → fila de saída (dispositivo de mentira)."""

    def setUp(self):
        limpar()
        self.estados = []

        class Saida:
            abriu = fechou = False

            def abrir(s):
                s.abriu = True

            def fechar(s):
                s.fechou = True

        self.saida = Saida()
        self.r = m.Receptor(CHAVE, porta=0, host="127.0.0.1", saida=self.saida,
                            ao_estado=lambda e, d="": self.estados.append(e))
        self.r.iniciar()
        self.cel = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.cel.settimeout(2)

    def tearDown(self):
        self.cel.close()
        self.r.parar()

    def test_envio_chega_na_fila_e_confirma(self):
        destino = ("127.0.0.1", self.r.porta)
        sessao = int(time.time())
        for seq in range(10):
            self.cel.sendto(m.cifrar(CHAVE, sessao, seq, bytes([seq]) * 960), destino)
        self.cel.sendto(m.cifrar(CHAVE, sessao, 3, PCM), destino)  # repetido
        self.cel.sendto(m.cifrar(bytes(32), sessao, 50, PCM), destino)  # chave errada
        ack = self.cel.recv(64)  # a 1ª aceita já confirma
        self.assertEqual(ack[:4], b"RTMA")
        self.assertEqual(struct.unpack(">II", ack[4:12])[0], sessao)
        self.assertTrue(m.ler_sessao()[0] == sessao or self._esperar(lambda: m.ler_sessao()[0] == sessao))
        self.assertTrue(self._esperar(lambda: self.r.aceitos == 10))
        time.sleep(0.1)
        self.assertEqual(self.r.aceitos, 10)
        self.assertEqual(len(self.r.fila.blocos), m.FILA_MAX)  # 10 chegaram, ficam os 6 mais novos
        self.assertEqual(self.r.fila.tirar(960), bytes([4]) * 960)
        self.assertEqual(self.estados, ["aguardando", "recebendo"])
        self.assertTrue(self.saida.abriu)
        with self.assertRaises(socket.timeout):  # no máximo 1 confirmação por segundo
            self.cel.recv(64)

    def test_repeticao_nao_passa_apos_reiniciar(self):
        sessao = 5000
        self.cel.bind(("127.0.0.1", 0))
        origem = self.cel.getsockname()
        pacotes = [m.cifrar(CHAVE, sessao, seq, PCM) for seq in range(5)]
        for i, pacote in enumerate(pacotes):  # dentro do mesmo segundo: só o parar() grava os últimos
            self.assertTrue(self.r.receber(pacote, origem, 100.0 + i * 0.01))
        self.r.parar()
        self.assertEqual(m.ler_sessao(), (sessao, 4))
        self.r = m.Receptor(CHAVE, porta=0, host="127.0.0.1")
        self.r.iniciar()
        for pacote in pacotes:
            self.assertFalse(self.r.receber(pacote, origem))
        # dentro da margem ainda recusa; passada a margem, o celular volta a ser aceito (~2 s)
        self.assertFalse(self.r.receber(m.cifrar(CHAVE, sessao, 5, PCM), origem))
        self.assertTrue(self.r.receber(m.cifrar(CHAVE, sessao, 5 + m.MARGEM_SEQ, PCM), origem))

    def test_seq_gravado_periodicamente(self):
        self.cel.bind(("127.0.0.1", 0))
        for seq, agora in ((0, 100.0), (1, 100.5), (2, 101.2)):
            self.r.receber(m.cifrar(CHAVE, 7000, seq, PCM), self.cel.getsockname(), agora)
        self.assertEqual(m.ler_sessao(), (7000, 2))

    def test_nivel_desde_e_copia_para_escuta(self):
        self.cel.bind(("127.0.0.1", 0))
        niveis = []
        self.r.ao_nivel = niveis.append
        self.r.escuta = m.Fila()
        alto = struct.pack("<480h", *([16384] * 480))
        self.assertTrue(self.r.receber(m.cifrar(CHAVE, 9000, 0, alto), self.cel.getsockname(), 100.0))
        self.assertGreater(self.r.desde, 0)
        self.assertAlmostEqual(self.r.nivel, 0.5)
        self.assertEqual(niveis, [0.5])  # o 1º já publica; depois, no máximo a cada NIVEL_INTERVALO
        self.r.receber(m.cifrar(CHAVE, 9000, 1, bytes(960)), self.cel.getsockname(), 100.01)
        self.assertEqual(len(niveis), 1)
        self.assertLess(self.r.nivel, 0.5)  # o pico cai devagar, sem zerar no silêncio
        self.assertEqual(self.r.escuta.tirar(960), alto)
        self.r.parar()
        self.assertEqual((self.r.desde, self.r.nivel), (0.0, 0.0))

    def test_parar_fecha_porta(self):
        porta = self.r.porta
        self.r.parar()
        self.assertTrue(self.saida.fechou)
        self.assertEqual(self.estados[-1], "desligado")
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.bind(("127.0.0.1", porta))  # a porta ficou livre

    @staticmethod
    def _esperar(cond, limite=2.0):
        fim = time.time() + limite
        while not cond():
            if time.time() > fim:
                return False
            time.sleep(0.01)
        return True


if __name__ == "__main__":
    unittest.main()

package com.renantalk

import android.app.Activity
import android.os.Bundle
import android.os.Handler
import android.os.Looper
import android.view.ViewGroup
import android.view.WindowManager
import android.widget.FrameLayout
import android.widget.Toast
import com.renantalk.MesaCelular.Evento

/**
 * Cartão "Aguardando o PC", aberto pelo interruptor e pelo atalho do ícone. Fica na frente enquanto o PC não responde,
 * porque o Android só abre o microfone com o app na frente; sair dele cancela o pedido.
 * Com [ACAO_PERGUNTA] (toque no corpo da notificação) mostra a pergunta do PC no lugar da espera.
 */
class PedidoActivity : Activity() {
    private val principal = Handler(Looper.getMainLooper())
    private lateinit var cartao: CartaoPedido
    private var comecou = false
    private var saindo = false

    override fun onCreate(estado: Bundle?) {
        super.onCreate(estado)
        comecou = estado != null
        window.addFlags(WindowManager.LayoutParams.FLAG_DIM_BEHIND or WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)
        window.setDimAmount(0.32f)
        cartao = CartaoPedido(this)
        val raiz = FrameLayout(this)
        raiz.addView(cartao, FrameLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT))
        // no Android 15 a janela vai até o topo: o cartão desce da barra de status (antes disso a folga vem zerada)
        raiz.setOnApplyWindowInsetsListener { v, insets ->
            @Suppress("DEPRECATION") v.setPadding(insets.systemWindowInsetLeft, insets.systemWindowInsetTop, insets.systemWindowInsetRight, 0)
            insets
        }
        setContentView(raiz)
    }

    // em onResume, não em onCreate: daqui o pedido pode abrir o microfone na hora
    override fun onResume() {
        super.onResume()
        if (saindo) return
        Pedidos.tela = ::aoMudar
        if (!comecou) {
            comecou = true
            if (intent?.action != ACAO_PERGUNTA) {
                if (!Pedidos.pedir(this)) {
                    Toast.makeText(this, "Leia o QR do PC para parear.", Toast.LENGTH_LONG).show()
                }
            }
        }
        when {
            saindo -> Unit // os dois já tinham dito sim: abriu na hora
            Pedidos.perguntando -> {
                cartao.pergunta(Pedidos.nomeDoPc, recusar = { Pedidos.parar() }, permitir = { Pedidos.permitir(this) })
                cartao.entrar()
                cartao.post { Pedidos.visivel() }
            }
            Pedidos.aguardando -> cartao.espera { Pedidos.parar() }
            else -> fechar()
        }
    }

    override fun onStop() {
        super.onStop()
        Pedidos.tela = null
        if (!saindo && Pedidos.aguardando && !isChangingConfigurations) {
            Pedidos.parar()
            Toast.makeText(applicationContext, "Pedido cancelado.", Toast.LENGTH_SHORT).show()
        }
        if (!isChangingConfigurations) finish()
    }

    @Deprecated("Deprecated in Java")
    @Suppress("DEPRECATION")
    override fun onBackPressed() {
        if (Pedidos.aguardando) Pedidos.parar() else fechar() // a pergunta continua na notificação
    }

    override fun onDestroy() {
        principal.removeCallbacksAndMessages(null)
        super.onDestroy()
    }

    private fun aoMudar(evento: Evento) {
        val recado = Pedidos.recado(evento)
        when {
            evento == Evento.ESPERA -> { cartao.espera { Pedidos.parar() }; cartao.entrar() }
            evento == Evento.ABRIR -> { saindo = true; cartao.encolher(::fechar) }
            recado != null -> {
                saindo = true
                cartao.recado(recado.first, recado.second)
                principal.postDelayed({ cartao.sair(::fechar) }, 3000)
            }
            evento == Evento.ENCERREI -> { saindo = true; cartao.sair(::fechar) }
        }
    }

    private fun fechar() {
        saindo = true
        finish()
    }

    companion object {
        const val ACAO_PERGUNTA = "com.renantalk.PERGUNTA_PC"
    }
}

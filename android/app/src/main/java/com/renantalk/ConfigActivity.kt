package com.renantalk

import android.Manifest
import android.annotation.SuppressLint
import android.app.Activity
import android.app.AlertDialog
import android.content.ComponentName
import android.content.Intent
import android.content.pm.PackageInstaller
import android.content.pm.PackageManager
import android.graphics.Paint
import android.graphics.Color
import android.graphics.Rect
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.os.Handler
import android.os.Looper
import android.provider.Settings
import android.text.InputType
import android.text.SpannableString
import android.text.Spanned
import android.text.style.ForegroundColorSpan
import android.view.Gravity
import android.view.View
import android.view.ViewGroup
import android.view.WindowInsets
import android.view.inputmethod.EditorInfo
import android.view.inputmethod.InputMethodManager
import android.widget.Button
import android.widget.EditText
import android.widget.FrameLayout
import android.widget.LinearLayout
import android.widget.ScrollView
import android.widget.Switch
import android.widget.TextView
import android.widget.Toast
import com.google.mlkit.vision.barcode.common.Barcode
import com.google.mlkit.vision.codescanner.GmsBarcodeScannerOptions
import com.google.mlkit.vision.codescanner.GmsBarcodeScanning
import java.util.concurrent.Executors

/** Tela do app: estado, campo de teste e um ajuste por linha (microfone do PC, vocabulário, chave, ...). */
class ConfigActivity : Activity() {
    private val principal = Handler(Looper.getMainLooper())
    private val fundo = Executors.newSingleThreadExecutor()
    private lateinit var cofre: Cofre
    private lateinit var vocab: Vocabulario
    private lateinit var leitura: TextView
    private lateinit var selos: Fluxo
    private lateinit var passos: LinearLayout
    private lateinit var linhaMic: Linha
    private lateinit var linhaVocab: Linha
    private lateinit var linhaChave: Linha
    private lateinit var linhaOffline: Linha
    private lateinit var linhaAcess: Linha
    private lateinit var acoesNaoOuvidos: Fluxo
    private lateinit var linhaEscondidos: Linha
    private lateinit var linhaNaoOuvidos: Linha
    private lateinit var linhaAtualizacao: Linha
    private lateinit var linhas: List<Linha>
    private lateinit var chaveCampo: EditText
    private lateinit var chaveStatus: TextView
    private lateinit var offlineErro: TextView
    private lateinit var offlineBotao: Button
    private lateinit var listaVocab: Fluxo
    private lateinit var contador: TextView
    private lateinit var listaEscondidos: Fluxo
    private lateinit var atualizacaoStatus: TextView
    private lateinit var atualizacaoBotao: Button
    private lateinit var acessBotao: Button
    private lateinit var micSwitch: Switch
    private lateinit var rolagem: ScrollView
    private var novidade: Atualizador.Novidade? = null

    companion object {
        const val EXTRA_EXPLICAR = "explicar_acessibilidade"
        const val EXTRA_LIGAR_MICROFONE = "ligar_microfone_pc"
        private const val PEDIDO_MICROFONE_PC = 2
        private const val LINHA_ABERTA = "linha_aberta"
    }

    override fun onCreate(estado: Bundle?) {
        super.onCreate(estado)
        // no Android 8.0 os botões da barra de navegação são sempre brancos: sumiriam no tema claro
        if (Build.VERSION.SDK_INT < 27) window.navigationBarColor = Color.BLACK
        cofre = Cofre(this)
        vocab = Vocabulario(this)
        val coluna = coluna().apply {
            setPadding(px(22), px(22), px(22), px(32))
            isFocusableInTouchMode = true // senão o campo de teste ganha o foco sozinho ao abrir
        }
        montarEstado(coluna)
        coluna.addView(campoDeTeste())
        linhaMic = Linha(this, "Microfone do PC", ::alternar)
        montarMicrofonePc(linhaMic)
        linhaVocab = Linha(this, "Vocabulário", ::alternar)
        montarVocabulario(linhaVocab)
        linhaChave = Linha(this, "Chave Groq", ::alternar)
        montarChave(linhaChave)
        linhaOffline = Linha(this, "Modelo offline", ::alternar)
        montarOffline(linhaOffline)
        linhaAcess = Linha(this, "Acessibilidade", ::alternar)
        montarAcessibilidade(linhaAcess)
        linhaEscondidos = Linha(this, "Apps sem a aba", ::alternar)
        montarEscondidos(linhaEscondidos)
        linhaNaoOuvidos = Linha(this, "Áudios não ouvidos", ::alternar)
        montarNaoOuvidos(linhaNaoOuvidos)
        linhaAtualizacao = Linha(this, "Atualização", ::alternar)
        montarAtualizacao(linhaAtualizacao)
        linhas = listOf(linhaMic, linhaVocab, linhaChave, linhaOffline, linhaAcess, linhaEscondidos,
            linhaNaoOuvidos, linhaAtualizacao)
        coluna.addView(filete().apply { (layoutParams as LinearLayout.LayoutParams).topMargin = px(20) })
        linhas.forEach { coluna.addView(it) }
        coluna.addView(texto("O áudio de cada ditado vai só para a Groq transcrever, ou nem sai do celular quando o modelo offline entra. Só os áudios em que o app não ouviu voz ficam guardados, neste celular. " +
            "A chave fica cifrada pelo Android Keystore e não sai do celular.", 12f, R.color.apagado)
            .apply { setPadding(0, px(16), 0, 0) })
        rolagem = ScrollView(this).apply { addView(coluna); isFillViewport = true }
        desviarDasBarras(rolagem)
        setContentView(rolagem)
        estado?.getInt(LINHA_ABERTA, -1)?.let { linhas.getOrNull(it)?.aberta = true }
        tratarResultadoInstalacao(intent)
        if (estado == null) {
            if (intent.getBooleanExtra(EXTRA_EXPLICAR, false)) pedirAcessibilidade()
            tratarPareamento(intent)
            tratarAtalhoMicrofone(intent)
        }
        AtalhoActivity.publicar(this)
    }

    override fun onSaveInstanceState(estado: Bundle) {
        super.onSaveInstanceState(estado)
        estado.putInt(LINHA_ABERTA, linhas.indexOfFirst { it.aberta })
    }

    /** A partir do Android 15 a janela ocupa a tela toda: afasta das barras e do teclado. */
    private fun desviarDasBarras(raiz: View) {
        if (Build.VERSION.SDK_INT < 35) return // antes disso o sistema já faz (adjustResize)
        raiz.setOnApplyWindowInsetsListener { v, insets ->
            val i = insets.getInsets(
                WindowInsets.Type.systemBars() or WindowInsets.Type.displayCutout() or WindowInsets.Type.ime())
            // margem, não padding: é encolhendo que a rolagem traz o campo em foco para cima do teclado
            (v.layoutParams as ViewGroup.MarginLayoutParams).setMargins(i.left, i.top, i.right, i.bottom)
            v.requestLayout()
            WindowInsets.CONSUMED
        }
    }

    override fun onResume() {
        super.onResume()
        atualizarPassos()
        mostrarEscondidos() // a aba pode ter sido escondida num app enquanto esta tela estava fora
        mostrarNaoOuvidos()
        MicService.aoMudar = { mostrarMicrofonePc() }
        mostrarMicrofonePc()
        Offline.aoMudar = {
            mostrarOffline()
            Offline.erro?.let { avisarSeFechada(linhaOffline, it) }
        }
        mostrarOffline()
    }

    override fun onPause() {
        MicService.aoMudar = null
        Offline.aoMudar = null
        super.onPause()
    }

    override fun onWindowFocusChanged(temFoco: Boolean) {
        super.onWindowFocusChanged(temFoco)
        if (temFoco) atualizarPassos() // volta das configurações de acessibilidade
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        tratarResultadoInstalacao(intent)
        if (intent.getBooleanExtra(EXTRA_EXPLICAR, false)) pedirAcessibilidade()
        tratarPareamento(intent)
        tratarAtalhoMicrofone(intent)
    }

    override fun onDestroy() {
        fundo.shutdownNow()
        super.onDestroy()
    }

    // ---------- estado ----------

    private fun montarEstado(coluna: LinearLayout) {
        val marca = SpannableString("renan›talk").apply {
            setSpan(ForegroundColorSpan(getColor(R.color.apagado)), 5, 6, Spanned.SPAN_EXCLUSIVE_EXCLUSIVE)
        }
        coluna.addView(texto(marca, 16f, fonte = R.font.geist_mono_medium).apply { contentDescription = "RenanTalk" })
        coluna.addView(texto("Estado", 10.5f, R.color.apagado, R.font.geist_mono_medium).apply {
            isAllCaps = true
            letterSpacing = 0.1f
            setPadding(0, px(30), 0, px(10))
        })
        leitura = texto("", 54f, fonte = R.font.geist_semibold).apply {
            letterSpacing = -0.05f
            includeFontPadding = false
            setLineSpacing(0f, 0.95f)
            accessibilityLiveRegion = View.ACCESSIBILITY_LIVE_REGION_POLITE
            if (Build.VERSION.SDK_INT >= 28) isAccessibilityHeading = true
        }
        coluna.addView(leitura)
        selos = Fluxo(this, px(6)).apply { setPadding(0, px(16), 0, 0) }
        coluna.addView(selos)
        passos = coluna().apply { setPadding(0, px(14), 0, 0) }
        coluna.addView(passos)
    }

    private fun atualizarPassos() {
        val ligada = acessibilidadeLigada()
        val microfone = checkSelfPermission(Manifest.permission.RECORD_AUDIO) == PackageManager.PERMISSION_GRANTED
        val chave = cofre.ler()

        val faltam = listOf(microfone, ligada, chave.isNotEmpty()).count { !it }
        leitura.text = when {
            faltam == 0 -> "Pronto."
            faltam > 1 -> "Faltam $faltam passos."
            !microfone -> "Falta o microfone."
            !ligada -> "Falta a aba."
            else -> "Falta a chave."
        }

        selos.removeAllViews()
        selo("Microfone", microfone)
        selo("Aba", ligada)
        selo("Chave", chave.isNotEmpty())

        passos.removeAllViews()
        if (!microfone) passo("Permitir o microfone", "Permitir") {
            requestPermissions(arrayOf(Manifest.permission.RECORD_AUDIO), 1)
        }
        if (!ligada) {
            passo("Ligar a aba", "Ligar", "Acessibilidade › Apps baixados › RenanTalk") { explicarAcessibilidade() }
        }
        if (chave.isEmpty()) passo("Cadastrar a chave", "Colar a chave") { abrirChave() }
        // não entra na conta do "Pronto.": o ditado funciona sem ela
        if (cofre.lerMicrofone().isNotEmpty() && !PerguntaPc.avisosLigados(this)) {
            passo("Permitir notificações", "Permitir", "Sem elas, o pedido do PC não aparece com o celular bloqueado") {
                startActivity(Intent(Settings.ACTION_APP_NOTIFICATION_SETTINGS).putExtra(Settings.EXTRA_APP_PACKAGE, packageName))
            }
        }

        mostrarChave(chave)
        atualizarAcessibilidade(ligada)
    }

    private fun selo(nome: String, ok: Boolean) {
        val cor = if (ok) R.color.texto else R.color.apagado
        selos.addView(texto(nome, 10.5f, cor, R.font.geist_mono_medium).apply {
            isAllCaps = true
            letterSpacing = 0.06f
            background = forma(99, contorno = R.color.linha)
            setPadding(px(9), px(6), px(9), px(6))
            val ponto = forma(99, if (ok) R.color.azul else R.color.apagado).apply { setBounds(0, 0, px(5), px(5)) }
            setCompoundDrawables(ponto, null, null, null)
            compoundDrawablePadding = px(6)
            contentDescription = "$nome: ${if (ok) "ok" else "falta"}"
        })
    }

    /** Passo que falta; o primeiro da lista leva o botão azul (ação principal da tela). */
    private fun passo(rotulo: String, acao: String, dica: String? = null, aoClicar: (View) -> Unit) {
        val linha = linhaDeTexto(rotulo, dica?.let { texto(it, 12.5f, R.color.apagado) })
        linha.addView(tecla(acao, principal = passos.childCount == 0, aoClicar = aoClicar),
            LinearLayout.LayoutParams(-2, -2).apply { marginStart = px(12) })
        passos.addView(filete())
        passos.addView(linha)
    }

    // ---------- teste ----------

    /** Campo para experimentar. A pílula só abre o teclado, onde aparece a aba de verdade: não grava sozinha. */
    private fun campoDeTeste(): View {
        val campo = campo("Fale aqui…").apply {
            textSize = 15f
            gravity = Gravity.TOP
            minHeight = px(118)
            background = comFoco(20, R.color.superficie, R.color.linha)
            setPadding(px(18), px(16), px(18), px(28))
            inputType = InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_FLAG_MULTI_LINE or
                InputType.TYPE_TEXT_FLAG_CAP_SENTENCES
        }
        val pilula = tecla("Ditar") { digitar(campo) }.apply {
            textSize = 15f
            typeface = resources.getFont(R.font.geist_semibold)
            background = tocavel(forma(22, R.color.superficie2, R.color.contorno), 22, 2)
            val microfone = getDrawable(R.drawable.ic_mic)!!.mutate()
            microfone.setTint(getColor(R.color.azul))
            microfone.setBounds(0, 0, px(18), px(18))
            setCompoundDrawables(microfone, null, null, null)
            compoundDrawablePadding = px(9)
            setPadding(px(15), px(2), px(20), px(2))
            elevation = px(6).toFloat()
            contentDescription = "Ditar: abre o teclado no campo de teste"
        }
        val caixa = FrameLayout(this).apply { clipChildren = false; clipToPadding = false }
        caixa.addView(campo, FrameLayout.LayoutParams(-1, -2).apply { bottomMargin = px(24) })
        caixa.addView(pilula, FrameLayout.LayoutParams(-2, -2, Gravity.BOTTOM or Gravity.CENTER_HORIZONTAL))
        return coluna().apply {
            setPadding(0, px(16), 0, 0)
            addView(caixa)
            addView(texto("Segure a aba e fale, ou toque para começar e toque para enviar.", 12.5f, R.color.apagado)
                .apply { gravity = Gravity.CENTER; setPadding(0, px(8), 0, 0) })
        }
    }

    // ---------- linhas ----------

    /** Abre a linha tocada e fecha as outras; tocar de novo fecha. */
    private fun alternar(linha: Linha) {
        if (linha.aberta) linha.aberta = false else abrir(linha)
    }

    private fun abrir(linha: Linha, noTopo: Boolean = false) {
        linhas.forEach { it.aberta = it === linha }
        rolagem.post {
            if (noTopo) rolagem.smoothScrollTo(0, linha.top)
            else linha.requestRectangleOnScreen(Rect(0, 0, linha.width, linha.height))
        }
    }

    private fun abrirNoTopo(linha: Linha) = abrir(linha, noTopo = true)

    /** Erro que chega com a linha fechada: o texto dela não está à vista, então sai também num aviso. */
    private fun avisarSeFechada(linha: Linha, erro: String) {
        if (!linha.aberta) Toast.makeText(this, erro, Toast.LENGTH_LONG).show()
    }

    private fun apoio(t: String) = texto(t, 12.5f, R.color.apagado).apply { setPadding(0, 0, 0, px(8)) }

    private fun abrirChave() {
        abrirNoTopo(linhaChave)
        digitar(chaveCampo)
    }

    private fun digitar(campo: EditText) {
        campo.requestFocus()
        getSystemService(InputMethodManager::class.java).showSoftInput(campo, 0)
    }

    private fun acessibilidadeLigada(): Boolean {
        val bolha = ComponentName(this, BolhaService::class.java)
        return Settings.Secure.getString(contentResolver, Settings.Secure.ENABLED_ACCESSIBILITY_SERVICES).orEmpty()
            .split(':').any { ComponentName.unflattenFromString(it) == bolha }
    }

    private fun montarAcessibilidade(linha: Linha) {
        linha.bloco.addView(apoio("Fica ligada até você desligar aqui ou no atalho das configurações rápidas."))
        acessBotao = tecla("Ligar") {
            if (acessibilidadeLigada()) {
                BolhaService.desligarAgora()
                // o Android leva um instante para tirar o serviço da lista
                principal.postDelayed({ atualizarPassos() }, 600)
            } else explicarAcessibilidade()
        }
        linha.bloco.addView(acessBotao, LinearLayout.LayoutParams(-2, -2))
    }

    private fun atualizarAcessibilidade(ligada: Boolean) {
        linhaAcess.valor.text = if (ligada) "Ligada" else "Desligada"
        acessBotao.text = if (ligada) "Desligar agora" else "Ligar"
    }

    /** Pedido vindo de fora (tile): mostra a linha e a explicação. */
    private fun pedirAcessibilidade() {
        abrirNoTopo(linhaAcess)
        explicarAcessibilidade()
    }

    /** Explica por que a acessibilidade precisa estar ligada e leva às configurações do sistema. */
    private fun explicarAcessibilidade() {
        AlertDialog.Builder(this)
            .setTitle("Ligar a acessibilidade")
            .setMessage("O RenanTalk usa o serviço de acessibilidade para mostrar a aba em cima do teclado e " +
                "escrever o texto ditado no campo. Ele fica ligado até você desligar.\n\n" +
                "Nas configurações, abra Apps baixados › RenanTalk e ligue.")
            .setPositiveButton("Abrir configurações") { _, _ ->
                startActivity(Intent(Settings.ACTION_ACCESSIBILITY_SETTINGS))
            }
            .setNegativeButton("Agora não", null)
            .show()
    }

    override fun onRequestPermissionsResult(codigo: Int, permissoes: Array<out String>, resultados: IntArray) {
        super.onRequestPermissionsResult(codigo, permissoes, resultados)
        atualizarPassos()
        if (codigo == PEDIDO_MICROFONE_PC) return respostaMicrofonePc(permissoes, resultados)
        if (resultados.firstOrNull() == PackageManager.PERMISSION_DENIED &&
            !shouldShowRequestPermissionRationale(Manifest.permission.RECORD_AUDIO)) {
            // negado de vez: só pelas configurações do sistema
            startActivity(Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS, Uri.parse("package:$packageName")))
        }
    }

    // ---------- chave ----------

    private fun montarChave(linha: Linha) {
        chaveStatus = texto("", 13f).apply { setPadding(0, 0, 0, px(8)); visibility = View.GONE }
        chaveCampo = campo("Cole a chave (gsk_…)").apply {
            inputType = InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_VARIATION_PASSWORD
            typeface = resources.getFont(R.font.geist_regular) // senha usa fonte monoespaçada por padrão
        }
        val salvar = tecla("Validar e salvar") { botao ->
            val chave = chaveCampo.text.toString().trim()
            if (chave.isEmpty()) return@tecla
            botao.isEnabled = false
            avisoChave("Validando na Groq…", R.color.apagado)
            fundo.execute {
                val erro = Groq.validar(chave)
                if (erro == null) cofre.salvar(chave)
                principal.post {
                    botao.isEnabled = true
                    if (erro == null) {
                        chaveCampo.text.clear()
                        chaveStatus.visibility = View.GONE
                        atualizarPassos()
                        Toast.makeText(this, "Chave salva.", Toast.LENGTH_SHORT).show()
                    } else {
                        avisoChave(erro, R.color.erro)
                        avisarSeFechada(linha, erro)
                    }
                }
            }
        }
        linha.bloco.addView(chaveStatus)
        linha.bloco.addView(chaveCampo)
        linha.bloco.addView(salvar, LinearLayout.LayoutParams(-2, -2).apply { topMargin = px(4) })
        linha.bloco.addView(texto("Crie uma chave gratuita em console.groq.com/keys", 12.5f, R.color.apagado))
    }

    private fun avisoChave(t: String, cor: Int) {
        chaveStatus.text = t
        chaveStatus.setTextColor(getColor(cor))
        chaveStatus.visibility = View.VISIBLE
    }

    private fun mostrarChave(chave: String) {
        linhaChave.valor.text = if (chave.isEmpty()) "Nenhuma" else "…${chave.takeLast(4)}"
        linhaChave.valor.contentDescription =
            if (chave.isEmpty()) "nenhuma chave salva" else "chave salva, termina em ${chave.takeLast(4)}"
    }

    // ---------- modelo offline ----------

    private fun montarOffline(linha: Linha) {
        linha.bloco.addView(apoio("Sem internet ou sem cota da Groq, o ditado é transcrito no próprio celular. " +
            "Só em português, e erra mais que a Groq."))
        offlineErro = texto("", 13f, R.color.erro).apply { setPadding(0, 0, 0, px(8)) }
        linha.bloco.addView(offlineErro)
        offlineBotao = tecla("") {
            when {
                Offline.progresso != null -> Offline.cancelar()
                Offline.baixado(this) -> Offline.apagar(this)
                else -> Offline.baixar(this)
            }
        }
        linha.bloco.addView(offlineBotao, LinearLayout.LayoutParams(-2, -2)) // o onResume preenche
    }

    private fun mostrarOffline() {
        val progresso = Offline.progresso
        val baixado = Offline.baixado(this)
        linhaOffline.valor.text = when {
            progresso != null -> "Baixando $progresso%"
            baixado -> "Pronto"
            else -> "Não baixado"
        }
        offlineBotao.text = when {
            progresso != null -> "Cancelar"
            baixado -> "Apagar (${Offline.DISCO_MB} MB)"
            else -> "Baixar (${Offline.BAIXA_MB} MB)"
        }
        offlineErro.text = Offline.erro
        offlineErro.visibility = if (Offline.erro == null) View.GONE else View.VISIBLE
    }

    // ---------- vocabulário ----------

    private fun montarVocabulario(linha: Linha) {
        linha.bloco.addView(apoio("Nomes, siglas e termos que o ditado deve escrever certo. Só neste celular."))
        val entrada = LinearLayout(this).apply { gravity = Gravity.CENTER_VERTICAL }
        val campo = campo("Novo termo").apply {
            setSingleLine()
            imeOptions = EditorInfo.IME_ACTION_DONE
        }
        val adicionar = {
            if (vocab.adicionar(campo.text.toString())) campo.text.clear()
            mostrarVocabulario()
        }
        campo.setOnEditorActionListener { _, _, _ -> adicionar(); true }
        entrada.addView(campo, LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1f)
            .apply { marginEnd = px(8) })
        entrada.addView(tecla("Adicionar") { adicionar() })
        linha.bloco.addView(entrada)
        contador = texto("", 12f, R.color.apagado).apply { setPadding(0, px(6), 0, px(2)) }
        linha.bloco.addView(contador)
        listaVocab = Fluxo(this, px(8), entre = 0) // a folga vertical já vem do toque de 48 dp
        linha.bloco.addView(listaVocab)
        mostrarVocabulario()
    }

    private fun mostrarVocabulario() {
        val termos = vocab.ler()
        val cabem = Regras.termosQueCabem(termos)
        linhaVocab.valor.text = when (termos.size) {
            0 -> "Nenhum termo"
            1 -> "1 termo"
            else -> "${termos.size} termos"
        }
        contador.text = "${Regras.promptVocabulario(termos.take(cabem)).length} de ${Regras.LIMITE_VOCAB} caracteres" +
            if (cabem < termos.size) " · ${termos.size - cabem} termo(s) riscado(s) ficam de fora" else ""
        listaVocab.removeAllViews()
        termos.forEachIndexed { i, termo ->
            listaVocab.addView(chip(termo, "Remover $termo") { vocab.remover(termo); mostrarVocabulario() }.apply {
                if (i >= cabem) { // não cabe no limite do prompt: fica de fora
                    paintFlags = paintFlags or Paint.STRIKE_THRU_TEXT_FLAG
                    setTextColor(getColor(R.color.apagado))
                }
            })
        }
        if (termos.isEmpty()) listaVocab.addView(texto("Nenhum termo ainda.", 13f, R.color.apagado))
    }

    /** Item removível das listas (termo do vocabulário, app sem a aba): tocar remove. */
    private fun chip(rotulo: String, descricao: String, aoTocar: () -> Unit) = texto("$rotulo  ✕", 14f).apply {
        gravity = Gravity.CENTER_VERTICAL
        background = tocavel(forma(10, R.color.superficie2, R.color.contorno), 10, 4)
        setPadding(px(12), px(10), px(12), px(10))
        minHeight = px(48)
        minWidth = px(48)
        contentDescription = descricao
        apertar()
        setOnClickListener { aoTocar() }
    }

    // ---------- apps sem a aba ----------

    private fun montarEscondidos(linha: Linha) {
        linha.bloco.addView(apoio("Para a aba não aparecer num app, arraste-a para o lado e solte em " +
            "“Esconder aqui”. Toque num app abaixo para ela voltar."))
        listaEscondidos = Fluxo(this, px(8), entre = 0) // a folga vertical já vem do toque de 48 dp
        linha.bloco.addView(listaEscondidos) // o onResume preenche
    }

    private fun mostrarEscondidos() {
        val prefs = getSharedPreferences(BolhaService.PREFS, MODE_PRIVATE)
        val pacotes = prefs.getStringSet(BolhaService.ESCONDIDOS, null) ?: emptySet()
        linhaEscondidos.valor.text = when (pacotes.size) {
            0 -> "Nenhum"
            1 -> "1 app"
            else -> "${pacotes.size} apps"
        }
        listaEscondidos.removeAllViews()
        // nome do app como aparece no celular; app desinstalado ou invisível fica com o nome do pacote
        pacotes.map { pacote ->
            pacote to runCatching {
                packageManager.getApplicationLabel(packageManager.getApplicationInfo(pacote, 0)).toString()
            }.getOrDefault(pacote)
        }.sortedBy { it.second.lowercase() }.forEach { (pacote, nome) ->
            listaEscondidos.addView(chip(nome, "Voltar a mostrar a aba em $nome") {
                val agora = prefs.getStringSet(BolhaService.ESCONDIDOS, null) ?: emptySet()
                prefs.edit().putStringSet(BolhaService.ESCONDIDOS, agora - pacote).apply()
                mostrarEscondidos()
            })
        }
        if (pacotes.isEmpty()) listaEscondidos.addView(texto("Nenhum app escondido.", 13f, R.color.apagado))
    }

    // ---------- áudios não ouvidos ----------

    private fun montarNaoOuvidos(linha: Linha) {
        linha.bloco.addView(apoio("Quando o app diz “Não ouvi sua voz”, o áudio fica aqui: os últimos " +
            "${NaoOuvidos.MAXIMO}, por até ${NaoOuvidos.DIAS} dias. Compartilhe para conferir a detecção."))
        acoesNaoOuvidos = Fluxo(this, px(8), entre = 0)
        acoesNaoOuvidos.addView(tecla("Compartilhar") { botao ->
            botao.isEnabled = false // montar o zip pode demorar
            Thread {
                val envio = runCatching { NaoOuvidos.compartilhar(this) }
                runOnUiThread {
                    botao.isEnabled = true
                    envio.mapCatching { startActivity(it) }.onFailure {
                        Toast.makeText(this, "Não consegui preparar os áudios.", Toast.LENGTH_LONG).show()
                    }
                }
            }.start()
        })
        acoesNaoOuvidos.addView(tecla("Apagar todos") { NaoOuvidos.apagar(this); mostrarNaoOuvidos() })
        linha.bloco.addView(acoesNaoOuvidos) // o onResume preenche
    }

    private fun mostrarNaoOuvidos() {
        NaoOuvidos.limpar(this) // os 30 dias valem mesmo sem outro "não ouvi"
        val quantos = NaoOuvidos.quantos(this)
        linhaNaoOuvidos.valor.text = if (quantos == 0) "Nenhum" else "$quantos"
        acoesNaoOuvidos.visibility = if (quantos == 0) View.GONE else View.VISIBLE
    }

    // ---------- microfone do PC ----------

    private fun montarMicrofonePc(linha: Linha) {
        linha.apoio.visibility = View.VISIBLE
        micSwitch = interruptor("Microfone do PC").apply {
            setOnCheckedChangeListener { _, marcado ->
                if (marcado == Pedidos.emUso) return@setOnCheckedChangeListener // só refletindo o pedido
                if (marcado) ligarMicrofonePc() else Pedidos.parar()
                // se o serviço não mudar (permissão, falha ao ligar), volta ao estado real
                principal.postDelayed({ mostrarMicrofonePc() }, 1000)
            }
        }
        linha.cabeca.addView(micSwitch, LinearLayout.LayoutParams(-2, -2).apply { marginStart = px(10) })
        linha.bloco.addView(apoio("No PC, abra Ajustes › Celular e leia o QR. Ligado, a voz vai cifrada " +
            "pelo Wi-Fi, mesmo com a tela apagada."))
        val botoes = Fluxo(this, px(8), entre = 0)
        botoes.addView(tecla("Ler QR do PC") { lerQr() })
        botoes.addView(tecla("Colar código") { colarCodigo() })
        linha.bloco.addView(botoes)
    }

    private fun mostrarMicrofonePc() {
        val pareado = cofre.lerMicrofone().isNotEmpty()
        val estado = when {
            !pareado -> MicProtocolo.Estado.NAO_PAREADO
            else -> MicService.estado
        }
        linhaMic.apoio.text = if (Pedidos.aguardando) "Aguardando o PC…" else when (estado) {
            MicProtocolo.Estado.NAO_PAREADO -> "Não pareado"
            MicProtocolo.Estado.DESLIGADO -> "Pareado, desligado"
            MicProtocolo.Estado.CONECTANDO -> "Conectando…"
            MicProtocolo.Estado.CONECTADO -> "Conectado"
            MicProtocolo.Estado.SEM_RESPOSTA -> "PC não responde"
        }
        linhaMic.apoio.setTextColor(
            getColor(if (estado == MicProtocolo.Estado.SEM_RESPOSTA) R.color.erro else R.color.apagado))
        micSwitch.isChecked = Pedidos.emUso
        micSwitch.visibility = if (pareado) View.VISIBLE else View.GONE
    }

    private fun ligarMicrofonePc() {
        val faltam = buildList {
            add(Manifest.permission.RECORD_AUDIO)
            if (Build.VERSION.SDK_INT >= 33) add(Manifest.permission.POST_NOTIFICATIONS)
        }.filter { checkSelfPermission(it) != PackageManager.PERMISSION_GRANTED }
        if (faltam.isEmpty()) pedirAoPc() else requestPermissions(faltam.toTypedArray(), PEDIDO_MICROFONE_PC)
    }

    /** O PC pergunta antes: o microfone só abre depois do "Permitir" de lá. */
    private fun pedirAoPc() = startActivity(Intent(this, PedidoActivity::class.java))

    /**
     * Atalho do ícone sem PC pareado ou sem permissão: só mostra a linha. Não liga o microfone,
     * porque a tela é exportada e o extra pode vir de qualquer app; ligar é pelo interruptor.
     */
    private fun tratarAtalhoMicrofone(intent: Intent) {
        if (!intent.getBooleanExtra(EXTRA_LIGAR_MICROFONE, false)) return
        intent.removeExtra(EXTRA_LIGAR_MICROFONE) // não repetir ao voltar para a tela
        abrirNoTopo(linhaMic)
        if (cofre.lerMicrofone().isEmpty()) {
            Toast.makeText(this, "Leia o QR do PC para parear.", Toast.LENGTH_LONG).show()
        } else if (!Pedidos.emUso) {
            val semPermissao = checkSelfPermission(Manifest.permission.RECORD_AUDIO) != PackageManager.PERMISSION_GRANTED
            Toast.makeText(this, if (semPermissao) "Falta permitir o microfone: ligue o interruptor."
                else "Ligue o interruptor para usar o microfone no PC.", Toast.LENGTH_LONG).show()
        }
    }

    /** Sem notificação dá para ligar (o interruptor da tela desliga); sem microfone, não. */
    private fun respostaMicrofonePc(permissoes: Array<out String>, resultados: IntArray) {
        if (resultados.isEmpty()) return // pedido interrompido
        if (checkSelfPermission(Manifest.permission.RECORD_AUDIO) == PackageManager.PERMISSION_GRANTED) {
            pedirAoPc()
        } else if (Manifest.permission.RECORD_AUDIO in permissoes &&
            !shouldShowRequestPermissionRationale(Manifest.permission.RECORD_AUDIO)) {
            startActivity(Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS, Uri.parse("package:$packageName")))
        }
    }

    /** O QR do PC abre o app com renantalk://mic?…: valida, guarda cifrado e mostra a linha. */
    private fun tratarPareamento(intent: Intent?) {
        val uri = intent?.takeIf { it.action == Intent.ACTION_VIEW }?.dataString ?: return
        // reaberto pelos recentes: o link antigo não pode sobrescrever um pareamento mais novo
        if (intent.flags and Intent.FLAG_ACTIVITY_LAUNCHED_FROM_HISTORY != 0) return
        parear(uri)
    }

    /**
     * Leitor do Google (Play Services): não pede permissão de câmera.
     * A câmera do celular nem sempre abre o link.
     */
    private fun lerQr() {
        val opcoes = GmsBarcodeScannerOptions.Builder().setBarcodeFormats(Barcode.FORMAT_QR_CODE).build()
        GmsBarcodeScanning.getClient(this, opcoes).startScan()
            .addOnSuccessListener { parear(it.rawValue.orEmpty()) }
            .addOnFailureListener {
                Toast.makeText(this, "Leitor indisponível. Use \"Colar código\".", Toast.LENGTH_LONG).show()
            }
    }

    private fun colarCodigo() {
        val campo = EditText(this).apply { hint = "renantalk://mic?…" }
        AlertDialog.Builder(this)
            .setTitle("Colar código do PC")
            .setView(campo)
            .setNegativeButton("Cancelar", null)
            .setPositiveButton("OK") { _, _ -> parear(campo.text.toString().trim()) }
            .show()
    }

    private fun parear(uri: String) {
        val par = MicProtocolo.ler(uri)
        if (par == null) {
            Toast.makeText(this, "QR do PC inválido.", Toast.LENGTH_LONG).show()
            return
        }
        if (uri == cofre.lerMicrofone()) return concluirPareamento()
        // qualquer página ou app pode abrir este link: só troca de PC com o seu toque
        AlertDialog.Builder(this)
            .setTitle("Parear com este PC?")
            .setMessage("${par.hosts.joinToString()}\n\nSua voz passará a ser enviada para ele. " +
                "Só aceite se você acabou de ler o QR no seu computador.")
            .setNegativeButton("Cancelar", null)
            .setPositiveButton("Parear") { _, _ ->
                Pedidos.parar() // ligado com o pareamento antigo
                cofre.salvarMicrofone(uri)
                concluirPareamento()
            }
            .show()
    }

    private fun concluirPareamento() {
        Toast.makeText(this, "PC pareado.", Toast.LENGTH_SHORT).show()
        BolhaService.pareou()
        mostrarMicrofonePc()
        atualizarPassos()
        abrirNoTopo(linhaMic)
    }

    // ---------- atualização ----------

    private fun montarAtualizacao(linha: Linha) {
        linha.valor.text = "v${BuildConfig.VERSION_NAME}"
        atualizacaoStatus = apoio("Versão instalada: v${BuildConfig.VERSION_NAME} · ${BuildConfig.VERSAO_DATA}")
        atualizacaoBotao = tecla("Procurar atualização") { procurarOuInstalar() }
        linha.bloco.addView(atualizacaoStatus)
        linha.bloco.addView(atualizacaoBotao, LinearLayout.LayoutParams(-2, -2))
    }

    private fun procurarOuInstalar() {
        novidade?.let { return instalar(it) }
        if (Atualizador.ehDev) {
            atualizacaoStatus.text = "Versão de desenvolvimento: sem atualização automática."
            return
        }
        atualizacaoBotao.isEnabled = false
        atualizacaoStatus.text = "Procurando…"
        fundo.execute {
            val resultado = runCatching { Atualizador.procurar() }
            principal.post {
                atualizacaoBotao.isEnabled = true
                resultado.onSuccess { nova ->
                    getSharedPreferences("atualizacao", MODE_PRIVATE).edit().putString("nova", nova?.versao).apply()
                    novidade = nova
                    if (nova == null) {
                        linhaAtualizacao.valor.text = "Em dia"
                        atualizacaoStatus.text = "Você já está na mais recente (v${BuildConfig.VERSION_NAME})."
                    } else {
                        linhaAtualizacao.valor.text = "v${nova.versao} disponível"
                        atualizacaoStatus.text = "Nova versão disponível: v${nova.versao}"
                        atualizacaoBotao.text = "Baixar e instalar v${nova.versao}"
                    }
                }.onFailure { erroAtualizacao("Não consegui procurar atualização agora.") }
            }
        }
    }

    private fun erroAtualizacao(erro: String) {
        atualizacaoStatus.text = erro
        avisarSeFechada(linhaAtualizacao, erro)
    }

    private fun instalar(nova: Atualizador.Novidade) {
        if (!packageManager.canRequestPackageInstalls()) {
            Toast.makeText(this, "Permita instalar apps do RenanTalk e volte aqui.", Toast.LENGTH_LONG).show()
            startActivity(Intent(Settings.ACTION_MANAGE_UNKNOWN_APP_SOURCES, Uri.parse("package:$packageName")))
            return
        }
        atualizacaoBotao.isEnabled = false
        atualizacaoStatus.text = "Baixando v${nova.versao}…"
        fundo.execute {
            val resultado = runCatching { Atualizador.instalar(this, nova) }
            principal.post {
                atualizacaoBotao.isEnabled = true
                resultado.onFailure { erroAtualizacao("Falha ao baixar: ${it.message}") }
            }
        }
    }

    // Lint não enxerga a checagem do código aleatório (Atualizador.resultadoLegitimo), que barra intents forjados.
    @SuppressLint("UnsafeIntentLaunch")
    @Suppress("DEPRECATION")
    private fun tratarResultadoInstalacao(intent: Intent?) {
        if (intent?.action != Atualizador.ACAO_RESULTADO || !Atualizador.resultadoLegitimo(this, intent)) return
        when (intent.getIntExtra(PackageInstaller.EXTRA_STATUS, PackageInstaller.STATUS_FAILURE)) {
            PackageInstaller.STATUS_PENDING_USER_ACTION ->
                intent.getParcelableExtra<Intent>(Intent.EXTRA_INTENT)?.let { startActivity(it) }
            PackageInstaller.STATUS_SUCCESS -> Unit // o app é reiniciado pelo sistema
            else -> {
                val motivo = intent.getStringExtra(PackageInstaller.EXTRA_STATUS_MESSAGE) ?: "cancelada"
                atualizacaoStatus.text = "Instalação não concluída: $motivo"
                abrirNoTopo(linhaAtualizacao)
            }
        }
    }
}

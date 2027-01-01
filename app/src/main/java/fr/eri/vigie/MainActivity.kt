package fr.eri.vigie

import android.Manifest
import android.app.Activity
import android.app.AlertDialog
import android.content.Intent
import android.content.pm.PackageManager
import android.graphics.Color
import android.graphics.drawable.GradientDrawable
import android.os.Bundle
import android.speech.RecognizerIntent
import android.speech.tts.TextToSpeech
import android.text.TextUtils
import android.view.Gravity
import android.view.View
import android.view.ViewGroup
import android.view.inputmethod.EditorInfo
import android.webkit.CookieManager
import android.webkit.WebChromeClient
import android.webkit.WebResourceRequest
import android.webkit.WebView
import android.webkit.WebViewClient
import android.widget.*
import org.json.JSONArray
import org.json.JSONObject
import java.io.OutputStreamWriter
import java.net.HttpURLConnection
import java.net.URL
import java.util.Locale
import kotlin.concurrent.thread

/**
 * VIGIE — navigateur agent mobile d'Eri. ZÉRO configuration : adresse
 * MoodSync par défaut intégrée, agent démarré tout seul, rien à régler.
 * AUCUNE clé API dans l'APK : clés côté serveur MoodSync (~/private/.env),
 * l'app n'envoie que le cookie de session MoodSync d'Eri.
 * Agent : service permanent + boucle autonome (objectif -> vue numérotée ->
 * décision -> action -> nouvelle vue), confirmation avant irréversible,
 * « arrête » stoppe tout de suite.
 */
class MainActivity : Activity(), TextToSpeech.OnInitListener {

    private lateinit var web: WebView
    private lateinit var barreUrl: EditText
    private lateinit var commande: EditText
    private lateinit var statut: TextView
    private lateinit var liste: ListView
    private lateinit var boutonAgent: TextView
    private var elements: JSONArray = JSONArray()
    private var tts: TextToSpeech? = null
    private val historique = mutableListOf<String>()

    private val motsIrreversibles = listOf(
        "payer", "acheter", "commander", "supprimer", "publier", "envoyer",
        "delete", "pay now", "buy now", "place order", "publish")

    private fun dp(v: Int) = (v * resources.displayMetrics.density).toInt()

    private fun fond(couleur: Int, rayon: Int = 22) = GradientDrawable().apply {
        setColor(couleur); cornerRadius = dp(rayon).toFloat()
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        tts = TextToSpeech(this, this)
        // Agent qui tourne tout le temps, sans rien demander à Eri.
        try { startForegroundService(Intent(this, AgentService::class.java)) }
        catch (e: Exception) { try { startService(Intent(this, AgentService::class.java)) } catch (_: Exception) {} }

        val bleu = Color.rgb(0, 122, 255)
        val grisFond = Color.rgb(242, 242, 247)
        val racine = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL; setBackgroundColor(Color.WHITE)
        }

        // ---- barre du haut responsive : retour rond, URL pilule flexible, vue ronde
        val haut = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL; gravity = Gravity.CENTER_VERTICAL
            setPadding(dp(10), dp(10), dp(10), dp(6))
        }
        haut.addView(rond("‹", grisFond, Color.BLACK) {
            if (web.canGoBack()) web.goBack() })
        barreUrl = EditText(this).apply {
            hint = "Adresse ou recherche"; setSingleLine(true)
            textSize = 15f; setTextColor(Color.BLACK)
            background = fond(grisFond); setPadding(dp(16), dp(10), dp(16), dp(10))
            layoutParams = LinearLayout.LayoutParams(0, -2, 1f).apply {
                setMargins(dp(8), 0, dp(8), 0) }
            imeOptions = EditorInfo.IME_ACTION_GO
            setOnEditorActionListener { _, _, _ -> naviguer(text.toString()); true }
        }
        haut.addView(barreUrl)
        haut.addView(rond("☰", grisFond, Color.BLACK) { basculerVue() })
        racine.addView(haut)

        web = WebView(this).apply {
            layoutParams = LinearLayout.LayoutParams(-1, 0, 1f)
            settings.javaScriptEnabled = true
            settings.domStorageEnabled = true
            settings.useWideViewPort = true
            settings.loadWithOverviewMode = true
            webChromeClient = WebChromeClient()
            webViewClient = object : WebViewClient() {
                override fun shouldOverrideUrlLoading(v: WebView, r: WebResourceRequest): Boolean {
                    val s = r.url.scheme?.lowercase()
                    return s !in listOf("http", "https")
                }
                override fun onPageFinished(v: WebView, url: String) {
                    barreUrl.setText(url); extraire()
                }
            }
        }
        racine.addView(web)

        liste = ListView(this).apply {
            visibility = View.GONE
            layoutParams = LinearLayout.LayoutParams(-1, 0, 1f)
            divider = null; setPadding(dp(10), dp(6), dp(10), dp(6))
            setOnItemClickListener { _, _, pos, _ -> cliquer(pos + 1) }
        }
        racine.addView(liste)

        // ---- statut + pastille agent
        val ligneStatut = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL; gravity = Gravity.CENTER_VERTICAL
            setPadding(dp(14), dp(6), dp(14), dp(2))
        }
        statut = TextView(this).apply {
            text = "Agent actif. Dis « termine mon travail » ou « ouvre wikipedia.org »."
            textSize = 13f; setTextColor(Color.rgb(60, 60, 67))
            maxLines = 2; ellipsize = TextUtils.TruncateAt.END
            layoutParams = LinearLayout.LayoutParams(0, -2, 1f)
        }
        ligneStatut.addView(statut)
        boutonAgent = TextView(this).apply {
            text = "● Agent"; textSize = 13f; setTextColor(Color.WHITE)
            background = fond(bleu, 16); setPadding(dp(12), dp(6), dp(12), dp(6))
            setOnClickListener { if (AgentEtat.boucleActive) arreterBoucle("Arrêté.") else
                dire("Agent actif. Donne-moi un objectif, je m'en occupe.") }
        }
        ligneStatut.addView(boutonAgent)
        racine.addView(ligneStatut)

        // ---- commande pilule + micro rond + envoi rond bleu
        val bas = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL; gravity = Gravity.CENTER_VERTICAL
            setPadding(dp(10), dp(6), dp(10), dp(12))
        }
        commande = EditText(this).apply {
            hint = "Dis ou écris ta commande"; setSingleLine(true)
            textSize = 16f; setTextColor(Color.BLACK)
            background = fond(grisFond); setPadding(dp(16), dp(12), dp(16), dp(12))
            layoutParams = LinearLayout.LayoutParams(0, -2, 1f)
            imeOptions = EditorInfo.IME_ACTION_SEND
            setOnEditorActionListener { _, _, _ -> envoyer(); true }
        }
        bas.addView(commande)
        bas.addView(rond("🎤", grisFond, Color.BLACK) { ecouter() }.apply {
            (layoutParams as LinearLayout.LayoutParams).setMargins(dp(8), 0, dp(8), 0) })
        bas.addView(rond("↑", bleu, Color.WHITE) { envoyer() })
        racine.addView(bas)

        setContentView(racine)
        web.loadUrl("https://fr.wikipedia.org")
    }

    private fun rond(texte: String, fondC: Int, texteC: Int, action: () -> Unit) =
        TextView(this).apply {
            text = texte; textSize = 20f; gravity = Gravity.CENTER
            setTextColor(texteC); background = fond(fondC, 24)
            layoutParams = LinearLayout.LayoutParams(dp(46), dp(46))
            setOnClickListener { action() }
        }

    private fun envoyer() {
        val t = commande.text.toString(); commande.setText(""); executer(t)
    }

    override fun onInit(status: Int) {
        if (status == TextToSpeech.SUCCESS) tts?.language = Locale.FRENCH
    }

    private fun dire(texte: String) {
        statut.text = texte
        tts?.speak(texte.take(300), TextToSpeech.QUEUE_FLUSH, null, "vigie")
    }

    private fun majAgent() {
        boutonAgent.text = if (AgentEtat.boucleActive) "● Étape ${AgentEtat.etape}" else "● Agent"
        boutonAgent.background = fond(
            if (AgentEtat.boucleActive) Color.rgb(52, 199, 89) else Color.rgb(0, 122, 255), 16)
    }

    // ------------------------------------------------------------ navigation
    private fun naviguer(saisie: String) {
        var url = saisie.trim(); if (url.isEmpty()) return
        if (!url.contains("://")) {
            url = if (url.contains(".") && !url.contains(" ")) "https://$url"
            else "https://duckduckgo.com/?q=" + java.net.URLEncoder.encode(url, "UTF-8")
        }
        if (!url.startsWith("https://") && !url.startsWith("http://")) {
            dire("Adresse refusée."); return
        }
        liste.visibility = View.GONE; web.visibility = View.VISIBLE
        web.loadUrl(url)
    }

    private val jsExtraction = """
        (() => {
          const els = [];
          const sel = 'a[href],button,input,textarea,select,[role="button"],[role="link"],[role="tab"]';
          window.__vigieEls = [];
          const nomDe = el => (el.getAttribute('aria-label') || el.innerText || el.value ||
            el.placeholder || el.title || '').replace(/\s+/g,' ').trim();
          for (const el of document.querySelectorAll(sel)) {
            const r = el.getBoundingClientRect(), st = getComputedStyle(el);
            if (r.width < 2 || r.height < 2 || st.display === 'none' ||
                st.visibility === 'hidden' || el.disabled) continue;
            const nom = nomDe(el);
            if (!nom && el.tagName !== 'INPUT') continue;
            window.__vigieEls.push(el);
            els.push({role: el.getAttribute('role') || el.tagName.toLowerCase(),
              nom: nom || el.type || 'champ', href: el.href || '', type: el.type || ''});
            if (els.length >= 200) break;
          }
          return JSON.stringify({url: location.href, titre: document.title, elements: els,
            texte: (document.body ? document.body.innerText : '').slice(0, 6000),
            captcha: /captcha|je ne suis pas un robot/i.test(document.body ? document.body.innerText.slice(0,3000) : '')});
        })()
    """.trimIndent()

    private fun extraire(apres: (() -> Unit)? = null) {
        web.evaluateJavascript(jsExtraction) { brut ->
            try {
                val data = JSONObject(JSONArray("[$brut]").getString(0))
                elements = data.optJSONArray("elements") ?: JSONArray()
                val lignes = (0 until elements.length()).map { i ->
                    val e = elements.getJSONObject(i)
                    "[${i + 1}] ${e.optString("nom").take(90)}"
                }
                liste.adapter = object : ArrayAdapter<String>(this, 0, lignes) {
                    override fun getView(pos: Int, v: View?, parent: ViewGroup): View {
                        val t = (v as? TextView) ?: TextView(context)
                        t.text = lignes[pos]; t.textSize = 15f
                        t.setTextColor(Color.BLACK)
                        t.setPadding(dp(14), dp(13), dp(14), dp(13))
                        t.background = fond(Color.rgb(242, 242, 247), 14)
                        t.layoutParams = AbsListView.LayoutParams(-1, -2).apply {
                            // marge via padding de la liste, simple et propre
                        }
                        return t
                    }
                }
                if (!AgentEtat.boucleActive) statut.text =
                    "${data.optString("titre")} — ${elements.length()} éléments numérotés" +
                    if (data.optBoolean("captcha")) " ⚠ CAPTCHA : à toi de le passer." else ""
                if (data.optBoolean("captcha") && AgentEtat.boucleActive)
                    arreterBoucle("CAPTCHA : je m'arrête, à toi de le passer.")
                apres?.invoke()
            } catch (e: Exception) {
                statut.text = "Extraction impossible sur cette page."
                apres?.invoke()
            }
        }
    }

    private fun basculerVue() {
        if (liste.visibility == View.VISIBLE) {
            liste.visibility = View.GONE; web.visibility = View.VISIBLE
        } else extraire { liste.visibility = View.VISIBLE; web.visibility = View.GONE }
    }

    // --------------------------------------------------------------- actions
    private fun cliquer(ref: Int, confirme: Boolean = false, apres: (() -> Unit)? = null) {
        if (ref < 1 || ref > elements.length()) {
            dire("Numéro $ref absent."); apres?.invoke(); return }
        val nom = elements.getJSONObject(ref - 1).optString("nom")
        if (!confirme && motsIrreversibles.any { nom.lowercase().contains(it) }) {
            // Boucle en pause pendant la confirmation : jamais d'irréversible seul.
            AlertDialog.Builder(this)
                .setTitle("Confirmer ?")
                .setMessage("« $nom » peut être irréversible. Je clique ?")
                .setPositiveButton("Oui, clique") { _, _ -> cliquer(ref, true, apres) }
                .setNegativeButton("Non") { _, _ ->
                    if (AgentEtat.boucleActive) arreterBoucle("D'accord, je n'ai pas cliqué.") }
                .show()
            return
        }
        historique.add("clic [$ref] $nom")
        liste.visibility = View.GONE; web.visibility = View.VISIBLE
        web.evaluateJavascript(
            "window.__vigieEls[${ref - 1}] && (window.__vigieEls[${ref - 1}].scrollIntoView({block:'center'}), window.__vigieEls[${ref - 1}].click(), 'ok')") {
            web.postDelayed({ extraire { apres?.invoke() } }, 1400)
        }
        statut.text = "Clic [$ref] « $nom »"
    }

    private fun taper(ref: Int, texte: String, entree: Boolean, apres: (() -> Unit)? = null) {
        if (ref < 1 || ref > elements.length()) {
            dire("Numéro $ref absent."); apres?.invoke(); return }
        if (elements.getJSONObject(ref - 1).optString("type") == "password") {
            dire("Champ mot de passe : je ne le remplis jamais.")
            if (AgentEtat.boucleActive) arreterBoucle("Mot de passe demandé : à toi.") else apres?.invoke()
            return
        }
        historique.add("tape « $texte » dans [$ref]")
        val jsTexte = JSONObject.quote(texte)
        web.evaluateJavascript("""
            (() => { const el = window.__vigieEls[${ref - 1}]; if (!el) return 'absent';
              el.focus(); el.value = $jsTexte;
              el.dispatchEvent(new Event('input', {bubbles:true}));
              el.dispatchEvent(new Event('change', {bubbles:true}));
              ${if (entree) "if (el.form) el.form.requestSubmit ? el.form.requestSubmit() : el.form.submit();" else ""}
              return 'ok'; })()
        """.trimIndent()) { web.postDelayed({ extraire { apres?.invoke() } }, 1400) }
        statut.text = "Texte tapé dans [$ref]"
    }

    // ------------------------------------------------------- voix + routage
    private fun ecouter() {
        if (checkSelfPermission(Manifest.permission.RECORD_AUDIO) != PackageManager.PERMISSION_GRANTED) {
            requestPermissions(arrayOf(Manifest.permission.RECORD_AUDIO), 1); return
        }
        val intent = Intent(RecognizerIntent.ACTION_RECOGNIZE_SPEECH).apply {
            putExtra(RecognizerIntent.EXTRA_LANGUAGE_MODEL, RecognizerIntent.LANGUAGE_MODEL_FREE_FORM)
            putExtra(RecognizerIntent.EXTRA_LANGUAGE, "fr-FR")
            putExtra(RecognizerIntent.EXTRA_PROMPT, "Dis ta commande VIGIE")
        }
        @Suppress("DEPRECATION") startActivityForResult(intent, 42)
    }

    @Deprecated("Deprecated in Java")
    override fun onActivityResult(requestCode: Int, resultCode: Int, data: Intent?) {
        super.onActivityResult(requestCode, resultCode, data)
        if (requestCode == 42 && resultCode == RESULT_OK) {
            val dit = data?.getStringArrayListExtra(RecognizerIntent.EXTRA_RESULTS)?.firstOrNull()
            if (!dit.isNullOrBlank()) executer(dit)
        }
    }

    /** Routage 3 routes d'Eri : calcul / réponse / web. */
    private fun router(texte: String): String {
        val bas = texte.lowercase()
        if (Regex("""\d\s*[-+*/x×]\s*\d""").containsMatchIn(bas) ||
            listOf("combien font", "calcule").any { bas.contains(it) }) return "calcul_terminal"
        if (listOf("cherche", "ouvre", "clique", "va sur", "météo", "meteo", "actualit",
                "tape", "descends", "lis la page").any { bas.contains(it) } ||
            Regex("""\b\w+\.(fr|com|net|org|io)\b""").containsMatchIn(bas)) return "recherche_web"
        return "reponse_directe"
    }

    private fun executer(texteBrut: String) {
        val texte = texteBrut.trim(); if (texte.isEmpty()) return
        val bas = texte.lowercase()
        if (bas in listOf("arrête", "arrete", "stop", "arrête tout", "stop tout")) {
            arreterBoucle("Arrêté."); return
        }
        when (router(texte)) {
            "calcul_terminal" -> {
                val expr = bas.replace("x", "*").replace("×", "*")
                    .replace(Regex("[^0-9.+\\-*/%() ]"), "").trim()
                dire(try { "$expr = ${Calcul.evaluer(expr)}" }
                     catch (e: Exception) { "Calcul refusé ou invalide." })
            }
            "recherche_web" -> {
                val mOuvre = Regex("""(?:ouvre|va sur)\s+(\S+)""").find(bas)
                val mClicNum = Regex("""clique(?:r)? sur (?:le |la )?(\d+)""").find(bas)
                val mTape = Regex("""(?:tape|écris|ecris)\s+(.+?)\s+dans (?:le |la )?(\d+)""").find(bas)
                when {
                    mOuvre != null && bas.split(" ").size <= 4 ->
                        naviguer(mOuvre.groupValues[1].trim('.', ','))
                    mClicNum != null -> cliquer(mClicNum.groupValues[1].toInt())
                    mTape != null -> taper(mTape.groupValues[2].toInt(), mTape.groupValues[1],
                        bas.contains("valide") || bas.contains("entrée"))
                    bas.contains("descends") -> web.evaluateJavascript("window.scrollBy(0,700)") { extraire() }
                    bas.contains("lis la page") -> extraire {
                        dire("${web.title}. ${elements.length()} éléments. Touche ☰ pour la liste.") }
                    bas.startsWith("clique") && bas.split(" ").size <= 6 -> {
                        val nom = bas.removePrefix("clique sur").removePrefix("clique").trim()
                        val idx = (0 until elements.length()).firstOrNull {
                            elements.getJSONObject(it).optString("nom").lowercase().contains(nom) }
                        if (idx != null) cliquer(idx + 1) else lancerBoucle(texte)
                    }
                    else -> lancerBoucle(texte)
                }
            }
            else -> lancerBoucle(texte)
        }
    }

    // ---------------------------------------------------------- boucle agent
    private fun lancerBoucle(objectif: String) {
        AgentEtat.objectif = objectif; AgentEtat.etape = 0
        AgentEtat.boucleActive = true; historique.clear(); majAgent()
        statut.text = "Je m'en occupe : $objectif"
        etapeSuivante()
    }

    private fun arreterBoucle(message: String) {
        AgentEtat.boucleActive = false; majAgent(); dire(message)
    }

    private fun etapeSuivante() {
        if (!AgentEtat.boucleActive) return
        if (AgentEtat.etape >= 20) {
            arreterBoucle("20 étapes faites, je m'arrête là. Dis-moi la suite."); return
        }
        AgentEtat.etape++; majAgent()
        extraire { if (AgentEtat.boucleActive) demanderMoodSync() }
    }

    /** Décision IA via MoodSync, zéro config : adresse par défaut, cookie de
     *  session seulement, clés côté serveur. 401 = Eri se connecte une fois
     *  à MoodSync dans VIGIE, ensuite ça marche tout seul. */
    private fun demanderMoodSync() {
        val base = "https://moodsync.alwaysdata.net"
        statut.text = "Étape ${AgentEtat.etape} : je réfléchis…"
        thread {
            try {
                val vue = (0 until minOf(elements.length(), 80)).joinToString("\n") { i ->
                    val e = elements.getJSONObject(i)
                    "[${i + 1}] ${e.optString("role")} ${e.optString("nom")}"
                }
                val corps = JSONObject().put("action", "decider")
                    .put("commande", AgentEtat.objectif)
                    .put("etape", AgentEtat.etape)
                    .put("historique", JSONArray(historique.takeLast(10)))
                    .put("url", web.url ?: "").put("vue", vue)
                val conn = URL("$base/vigie_api.php").openConnection() as HttpURLConnection
                conn.requestMethod = "POST"; conn.doOutput = true
                conn.connectTimeout = 15000; conn.readTimeout = 40000
                conn.setRequestProperty("Content-Type", "application/json")
                CookieManager.getInstance().getCookie(base)?.let {
                    conn.setRequestProperty("Cookie", it) }
                OutputStreamWriter(conn.outputStream).use { it.write(corps.toString()) }
                val code = conn.responseCode
                val flux = if (code in 200..299) conn.inputStream else conn.errorStream
                val reponse = flux?.bufferedReader()?.readText() ?: ""
                runOnUiThread {
                    if (!AgentEtat.boucleActive) return@runOnUiThread
                    when (code) {
                        401 -> {
                            arreterBoucle("Connecte-toi une fois à MoodSync ici, " +
                                "ensuite je travaille tout seul.")
                            naviguer(base)
                        }
                        503 -> arreterBoucle("Clé IA pas encore mise côté serveur MoodSync.")
                        200 -> {
                            val json = JSONObject(reponse)
                            when (json.optString("action")) {
                                "cliquer" -> cliquer(json.optInt("ref")) { etapeSuivante() }
                                "naviguer" -> {
                                    historique.add("ouvre ${json.optString("url")}")
                                    naviguer(json.optString("url"))
                                    web.postDelayed({ etapeSuivante() }, 2200)
                                }
                                "taper" -> taper(json.optInt("ref"), json.optString("texte"),
                                    json.optBoolean("entree")) { etapeSuivante() }
                                "termine", "reponse" ->
                                    arreterBoucle(json.optString("reponse", "Terminé."))
                                else -> arreterBoucle(json.optString("reponse", "Pas de réponse."))
                            }
                        }
                        else -> arreterBoucle("Serveur MoodSync : erreur $code.")
                    }
                }
            } catch (e: Exception) {
                runOnUiThread {
                    if (AgentEtat.boucleActive)
                        arreterBoucle("MoodSync injoignable. Vérifie ta connexion, puis redis-moi.")
                }
            }
        }
    }

    @Deprecated("Deprecated in Java")
    override fun onBackPressed() {
        if (liste.visibility == View.VISIBLE) basculerVue()
        else if (web.canGoBack()) web.goBack()
        else super.onBackPressed()
    }

    override fun onDestroy() { tts?.shutdown(); web.destroy(); super.onDestroy() }
    // Le service agent continue après la fermeture de l'écran : voulu.
}

/** Calcul exact, parseur récursif, aucun eval. */
object Calcul {
    fun evaluer(expr: String): Double {
        var pos = 0
        fun sauter() { while (pos < expr.length && expr[pos] == ' ') pos++ }
        lateinit var facteur: () -> Double
        lateinit var produit: () -> Double
        lateinit var somme: () -> Double
        facteur = {
            sauter()
            when {
                pos < expr.length && expr[pos] == '(' -> {
                    pos++; val v = somme(); sauter()
                    require(pos < expr.length && expr[pos] == ')'); pos++; v
                }
                pos < expr.length && expr[pos] == '-' -> { pos++; -facteur() }
                else -> {
                    val debut = pos
                    while (pos < expr.length && (expr[pos].isDigit() || expr[pos] == '.')) pos++
                    require(pos > debut); expr.substring(debut, pos).toDouble()
                }
            }
        }
        produit = {
            var v = facteur()
            var fini = false
            while (!fini) { sauter()
                if (pos >= expr.length) fini = true
                else when (expr[pos]) {
                    '*' -> { pos++; v *= facteur() }
                    '/' -> { pos++; v /= facteur() }
                    '%' -> { pos++; v %= facteur() }
                    else -> fini = true
                } }
            v
        }
        somme = {
            var v = produit()
            var fini = false
            while (!fini) { sauter()
                if (pos >= expr.length) fini = true
                else when (expr[pos]) {
                    '+' -> { pos++; v += produit() }
                    '-' -> { pos++; v -= produit() }
                    else -> fini = true
                } }
            v
        }
        val r = somme(); sauter(); require(pos == expr.length); return r
    }
}

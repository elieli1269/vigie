package fr.eri.vigie

import android.Manifest
import android.app.Activity
import android.app.AlertDialog
import android.content.Intent
import android.content.pm.PackageManager
import android.graphics.Color
import android.os.Bundle
import android.speech.RecognizerIntent
import android.speech.tts.TextToSpeech
import android.view.Gravity
import android.view.View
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
 * VIGIE — navigateur sémantique mobile d'Eri.
 * Page WebView -> vue texte numérotée [1] [2] -> clic/frappe par numéro,
 * commandes voix/texte FR, routage 3 routes (calcul / réponse / web).
 * AUCUNE clé API dans l'APK : les appels IA passent par le serveur MoodSync
 * authentifié (cookie de session MoodSync), clés côté serveur seulement.
 */
class MainActivity : Activity(), TextToSpeech.OnInitListener {

    private lateinit var web: WebView
    private lateinit var barreUrl: EditText
    private lateinit var commande: EditText
    private lateinit var statut: TextView
    private lateinit var liste: ListView
    private var elements: JSONArray = JSONArray()
    private var tts: TextToSpeech? = null
    private val prefs by lazy { getSharedPreferences("vigie", MODE_PRIVATE) }

    private val motsIrreversibles = listOf(
        "payer", "acheter", "commander", "supprimer", "publier", "envoyer",
        "delete", "pay now", "buy now", "place order", "publish")

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        tts = TextToSpeech(this, this)

        val racine = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL }

        val haut = LinearLayout(this).apply { orientation = LinearLayout.HORIZONTAL }
        barreUrl = EditText(this).apply {
            hint = "Adresse ou recherche"; setSingleLine(true)
            layoutParams = LinearLayout.LayoutParams(0, -2, 1f)
        }
        haut.addView(barreUrl)
        haut.addView(bouton("Aller") { naviguer(barreUrl.text.toString()) })
        haut.addView(bouton("Vue") { basculerVue() })
        haut.addView(bouton("⚙") { reglages() })
        racine.addView(haut)

        web = WebView(this).apply {
            layoutParams = LinearLayout.LayoutParams(-1, 0, 1f)
            settings.javaScriptEnabled = true
            settings.domStorageEnabled = true
            webChromeClient = WebChromeClient()
            webViewClient = object : WebViewClient() {
                override fun shouldOverrideUrlLoading(v: WebView, r: WebResourceRequest): Boolean {
                    val s = r.url.scheme?.lowercase()
                    return s !in listOf("http", "https") // bloque file:, intent:, javascript:
                }
                override fun onPageFinished(v: WebView, url: String) {
                    barreUrl.setText(url)
                    extraire()
                }
            }
        }
        racine.addView(web)

        liste = ListView(this).apply {
            visibility = View.GONE
            layoutParams = LinearLayout.LayoutParams(-1, 0, 1f)
            setOnItemClickListener { _, _, pos, _ -> cliquer(pos + 1) }
        }
        racine.addView(liste)

        statut = TextView(this).apply {
            text = "VIGIE prête. Dis ou écris : « ouvre wikipedia.org », « clique sur 3 »…"
            setPadding(16, 8, 16, 8); setBackgroundColor(Color.rgb(240, 244, 248))
        }
        racine.addView(statut)

        val bas = LinearLayout(this).apply { orientation = LinearLayout.HORIZONTAL }
        commande = EditText(this).apply {
            hint = "Commande (voix ou texte)"; setSingleLine(true)
            layoutParams = LinearLayout.LayoutParams(0, -2, 1f)
        }
        bas.addView(commande)
        bas.addView(bouton("🎤") { ecouter() })
        bas.addView(bouton("OK") { executer(commande.text.toString()) })
        racine.addView(bas)

        setContentView(racine)
        web.loadUrl(prefs.getString("accueil", "https://fr.wikipedia.org")!!)
    }

    private fun bouton(texte: String, action: () -> Unit) = Button(this).apply {
        text = texte; setOnClickListener { action() }
    }

    override fun onInit(status: Int) {
        if (status == TextToSpeech.SUCCESS) tts?.language = Locale.FRENCH
    }

    private fun dire(texte: String) {
        statut.text = texte
        tts?.speak(texte.take(300), TextToSpeech.QUEUE_FLUSH, null, "vigie")
    }

    // ------------------------------------------------------------ navigation
    private fun naviguer(saisie: String) {
        var url = saisie.trim()
        if (url.isEmpty()) return
        if (!url.contains("://")) {
            url = if (url.contains(".") && !url.contains(" "))
                "https://$url"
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
                    "[${i + 1}] ${e.optString("role")} « ${e.optString("nom").take(80)} »" +
                        if (e.optString("href").isNotEmpty()) " -> ${e.optString("href")}" else ""
                }
                liste.adapter = ArrayAdapter(this, android.R.layout.simple_list_item_1, lignes)
                statut.text = "${data.optString("titre")} — ${elements.length()} éléments numérotés" +
                    if (data.optBoolean("captcha")) " ⚠ CAPTCHA : à toi de le passer." else ""
                apres?.invoke()
            } catch (e: Exception) {
                statut.text = "Extraction impossible sur cette page."
            }
        }
    }

    private fun basculerVue() {
        if (liste.visibility == View.VISIBLE) {
            liste.visibility = View.GONE; web.visibility = View.VISIBLE
        } else {
            extraire { liste.visibility = View.VISIBLE; web.visibility = View.GONE }
        }
    }

    // --------------------------------------------------------------- actions
    private fun cliquer(ref: Int, confirme: Boolean = false) {
        if (ref < 1 || ref > elements.length()) { dire("Numéro $ref absent."); return }
        val nom = elements.getJSONObject(ref - 1).optString("nom")
        if (!confirme && motsIrreversibles.any { nom.lowercase().contains(it) }) {
            AlertDialog.Builder(this)
                .setTitle("Confirmer ?")
                .setMessage("« $nom » peut être irréversible. Je clique ?")
                .setPositiveButton("Oui, clique") { _, _ -> cliquer(ref, true) }
                .setNegativeButton("Non", null).show()
            return
        }
        liste.visibility = View.GONE; web.visibility = View.VISIBLE
        web.evaluateJavascript(
            "window.__vigieEls[${ref - 1}] && (window.__vigieEls[${ref - 1}].scrollIntoView({block:'center'}), window.__vigieEls[${ref - 1}].click(), 'ok')") {
            web.postDelayed({ extraire() }, 1200)
        }
        statut.text = "Clic [$ref] « $nom »"
    }

    private fun taper(ref: Int, texte: String, entree: Boolean) {
        if (ref < 1 || ref > elements.length()) { dire("Numéro $ref absent."); return }
        if (elements.getJSONObject(ref - 1).optString("type") == "password") {
            dire("Champ mot de passe : je ne le remplis jamais."); return
        }
        val jsTexte = JSONObject.quote(texte)
        web.evaluateJavascript("""
            (() => { const el = window.__vigieEls[${ref - 1}]; if (!el) return 'absent';
              el.focus(); el.value = $jsTexte;
              el.dispatchEvent(new Event('input', {bubbles:true}));
              el.dispatchEvent(new Event('change', {bubbles:true}));
              ${if (entree) "if (el.form) el.form.requestSubmit ? el.form.requestSubmit() : el.form.submit();" else ""}
              return 'ok'; })()
        """.trimIndent()) { web.postDelayed({ extraire() }, 1200) }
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
            if (!dit.isNullOrBlank()) { commande.setText(dit); executer(dit) }
        }
    }

    /** Routage 3 routes d'Eri. Repli règles étiqueté ; ÉCLUSE-3 se branchera
     *  via MoodSync quand son checkpoint existera (jamais de clé dans l'APK). */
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
                    mOuvre != null -> naviguer(mOuvre.groupValues[1].trim('.', ','))
                    mClicNum != null -> cliquer(mClicNum.groupValues[1].toInt())
                    mTape != null -> taper(mTape.groupValues[2].toInt(), mTape.groupValues[1],
                        bas.contains("valide") || bas.contains("entrée"))
                    bas.contains("descends") -> web.evaluateJavascript("window.scrollBy(0,700)") { extraire() }
                    bas.contains("lis la page") -> extraire {
                        dire("${web.title}. ${elements.length()} éléments. Touche Vue pour la liste numérotée.") }
                    bas.startsWith("clique") -> {
                        val nom = bas.removePrefix("clique sur").removePrefix("clique").trim()
                        val idx = (0 until elements.length()).firstOrNull {
                            elements.getJSONObject(it).optString("nom").lowercase().contains(nom) }
                        if (idx != null) cliquer(idx + 1) else dire("« $nom » introuvable dans la vue.")
                    }
                    else -> demanderMoodSync(texte)
                }
            }
            else -> demanderMoodSync(texte)
        }
    }

    /** Appel IA via MoodSync : cookie de session seulement, clés côté serveur. */
    private fun demanderMoodSync(texte: String) {
        val base = prefs.getString("moodsync", "")!!.trimEnd('/')
        if (base.isEmpty()) {
            dire("Route réponse/web libre : configure l'adresse MoodSync (⚙) pour l'IA. " +
                 "En local je sais ouvrir, cliquer, taper, calculer.")
            return
        }
        statut.text = "Je demande à MoodSync…"
        thread {
            try {
                val vue = (0 until minOf(elements.length(), 60)).joinToString("\n") { i ->
                    val e = elements.getJSONObject(i)
                    "[${i + 1}] ${e.optString("role")} ${e.optString("nom")}"
                }
                val corps = JSONObject().put("action", "decider")
                    .put("commande", texte).put("url", web.url ?: "").put("vue", vue)
                val conn = URL("$base/vigie_api.php").openConnection() as HttpURLConnection
                conn.requestMethod = "POST"; conn.doOutput = true
                conn.setRequestProperty("Content-Type", "application/json")
                CookieManager.getInstance().getCookie(base)?.let {
                    conn.setRequestProperty("Cookie", it) }
                OutputStreamWriter(conn.outputStream).use { it.write(corps.toString()) }
                val reponse = conn.inputStream.bufferedReader().readText()
                val json = JSONObject(reponse)
                runOnUiThread {
                    when (json.optString("action")) {
                        "cliquer" -> cliquer(json.optInt("ref"))
                        "naviguer" -> naviguer(json.optString("url"))
                        "taper" -> taper(json.optInt("ref"), json.optString("texte"),
                            json.optBoolean("entree"))
                        else -> dire(json.optString("reponse", "Pas de réponse."))
                    }
                }
            } catch (e: Exception) {
                runOnUiThread { dire("MoodSync injoignable ou session expirée : reconnecte-toi via ⚙.") }
            }
        }
    }

    private fun reglages() {
        val champ = EditText(this).apply {
            hint = "https://moodsync.alwaysdata.net"
            setText(prefs.getString("moodsync", ""))
        }
        AlertDialog.Builder(this)
            .setTitle("Serveur MoodSync (clés API là-bas, jamais ici)")
            .setView(champ)
            .setPositiveButton("Enregistrer") { _, _ ->
                prefs.edit().putString("moodsync", champ.text.toString().trim()).apply()
                dire("Adresse MoodSync enregistrée. Ouvre-la pour te connecter, la session servira d'accès.")
            }
            .setNeutralButton("Ouvrir MoodSync") { _, _ ->
                val base = champ.text.toString().trim()
                if (base.isNotEmpty()) naviguer(base)
            }
            .setNegativeButton("Annuler", null).show()
    }

    override fun onDestroy() { tts?.shutdown(); web.destroy(); super.onDestroy() }
}

/** Calcul exact, parseur récursif, aucun eval. */
object Calcul {
    fun evaluer(expr: String): Double {
        var pos = 0
        fun sauter() { while (pos < expr.length && expr[pos] == ' ') pos++ }
        // Lambdas lateinit : facteur/produit/somme se rappellent mutuellement,
        // une fonction locale Kotlin ne peut pas référencer une déclaration ultérieure.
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

package fr.eri.vigie

import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.app.Service
import android.content.Intent
import android.os.IBinder
import kotlin.concurrent.thread

/** État partagé entre l'écran et le service : l'agent tourne tout le temps. */
object AgentEtat {
    @Volatile var boucleActive = false
    @Volatile var objectif = ""
    @Volatile var etape = 0
}

/**
 * Service de premier plan : VIGIE reste vivante en arrière-plan (notification
 * permanente « Agent actif »), redémarre si le système la tue (START_STICKY).
 * Les actions WebView se font dans l'Activity quand elle est visible ; si
 * l'app passe en arrière-plan, la boucle se met en pause proprement et
 * reprend au retour, sans perdre l'objectif.
 */
class AgentService : Service() {
    @Volatile private var vivant = true

    override fun onBind(intent: Intent?): IBinder? = null

    override fun onCreate() {
        super.onCreate()
        val nm = getSystemService(NotificationManager::class.java)
        nm.createNotificationChannel(
            NotificationChannel("vigie-agent", "Agent VIGIE",
                NotificationManager.IMPORTANCE_LOW))
        startForeground(1, notification("Agent actif, prêt. Dis-moi quoi terminer."))
        thread {
            while (vivant) {
                Thread.sleep(8000)
                if (!vivant) break
                val texte = if (AgentEtat.boucleActive)
                    "Je travaille : ${AgentEtat.objectif.take(60)} (étape ${AgentEtat.etape})"
                else "Agent actif, prêt. Dis-moi quoi terminer."
                nm.notify(1, notification(texte))
            }
        }
    }

    private fun notification(texte: String): Notification {
        val ouvrir = PendingIntent.getActivity(
            this, 0, Intent(this, MainActivity::class.java),
            PendingIntent.FLAG_IMMUTABLE)
        return Notification.Builder(this, "vigie-agent")
            .setContentTitle("VIGIE")
            .setContentText(texte)
            .setSmallIcon(android.R.drawable.ic_dialog_info)
            .setContentIntent(ouvrir)
            .setOngoing(true)
            .build()
    }

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int =
        START_STICKY

    override fun onDestroy() { vivant = false; super.onDestroy() }
}

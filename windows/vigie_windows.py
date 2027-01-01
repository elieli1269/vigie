#!/usr/bin/env python3
"""VIGIE Windows (.exe) — navigateur agent d'Eri, zéro configuration.

Même agent que l'APK Android : page Chromium numérotée [1] [2] ...,
voix/texte FR, boucle autonome 20 étapes, confirmation avant
irréversible, mot de passe jamais rempli, CAPTCHA = arrêt humain.
Agent permanent : icône dans la zone de notification, fermer la fenêtre
ne tue pas l'agent (Quitter dans le menu de l'icône).
AUCUNE clé API dans l'exe : clés côté serveur MoodSync seulement,
l'app n'envoie que le cookie de session MoodSync d'Eri.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import threading
import urllib.error
import urllib.request

# routage.py vit à la racine du repo (dev) ; PyInstaller l'embarque (build).
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from vigie_core import (  # noqa: E402
    BASE_MOODSYNC, ETAPES_MAX, JS_EXTRACTION, PAGE_DEPART,
    action_irreversible, est_arret, js_cliquer, js_taper,
    normaliser_url, schema_autorise, valider_decision, vue_numerotee,
)


def auto_test() -> int:
    """Vérification sans fenêtre, pour le build GitHub Actions."""
    assert normaliser_url("wikipedia.org") == "https://wikipedia.org"
    assert normaliser_url("javascript:alert(1)") is None
    assert action_irreversible("Payer maintenant")
    assert valider_decision({"action": "cliquer", "ref": 3})["ref"] == 3
    assert valider_decision({"action": "nimporte"})["action"] == "reponse"
    return 0


if "--self-test" in sys.argv:
    raise SystemExit(auto_test())

from PySide6.QtCore import QObject, Qt, QTimer, QUrl, Signal  # noqa: E402
from PySide6.QtGui import QAction, QIcon, QPixmap  # noqa: E402
from PySide6.QtWidgets import (  # noqa: E402
    QApplication, QHBoxLayout, QLabel, QLineEdit, QListWidget,
    QMainWindow, QMenu, QMessageBox, QPushButton, QSplitter,
    QSystemTrayIcon, QVBoxLayout, QWidget,
)
from PySide6.QtWebEngineCore import QWebEnginePage, QWebEngineProfile  # noqa: E402
from PySide6.QtWebEngineWidgets import QWebEngineView  # noqa: E402

import routage  # noqa: E402

STYLE = """
QWidget { background: #ffffff; color: #000000; font-size: 15px; }
QLineEdit { background: #f2f2f7; border: none; border-radius: 20px;
            padding: 10px 16px; }
QPushButton#rond { background: #f2f2f7; border: none; border-radius: 23px;
                   min-width: 46px; min-height: 46px; font-size: 20px; }
QPushButton#envoi { background: #007aff; color: #ffffff; border: none;
                    border-radius: 23px; min-width: 46px; min-height: 46px;
                    font-size: 20px; }
QPushButton#agent { background: #007aff; color: #ffffff; border: none;
                    border-radius: 16px; padding: 6px 14px; }
QPushButton#agentActif { background: #34c759; }
QListWidget { border: none; }
QListWidget::item { background: #f2f2f7; border-radius: 14px;
                    padding: 13px 14px; margin: 4px 8px; }
QLabel#statut { color: #3c3c43; font-size: 13px; }
"""


class PageSure(QWebEnginePage):
    """http/https seulement : file:, javascript:, intent: bloqués."""

    def acceptNavigationRequest(self, url, type_nav, cadre_principal):
        return schema_autorise(url.toString())


class Pont(QObject):
    """Résultats des fils (réseau, voix) ramenés sur le fil fenêtre."""
    reponse_moodsync = Signal(int, str)
    voix_entendue = Signal(str)


class Fenetre(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("VIGIE")
        self.resize(1280, 860)
        self.setStyleSheet(STYLE)
        self.elements: list[dict] = []
        self.historique: list[str] = []
        self.objectif = ""
        self.etape = 0
        self.boucle_active = False
        self.quitter_vraiment = False
        self.cookies: dict[tuple[str, str], str] = {}
        self.pont = Pont()
        self.pont.reponse_moodsync.connect(self._reponse_moodsync)
        self.pont.voix_entendue.connect(self.executer)

        # Profil persistant : session MoodSync conservée, zéro configuration.
        dossier = os.path.join(
            os.environ.get("LOCALAPPDATA") or tempfile.gettempdir(), "VIGIE")
        self.profil = QWebEngineProfile("vigie", self)
        self.profil.setPersistentStoragePath(os.path.join(dossier, "profil"))
        self.profil.setCachePath(os.path.join(dossier, "cache"))
        from PySide6.QtWebEngineCore import QWebEngineProfile as _Profil
        self.profil.setPersistentCookiesPolicy(
            _Profil.PersistentCookiesPolicy.ForcePersistentCookies)
        self.profil.cookieStore().cookieAdded.connect(self._cookie_ajoute)
        self.profil.cookieStore().loadAllCookies()

        self.web = QWebEngineView()
        self.web.setPage(PageSure(self.profil, self.web))
        self.web.loadFinished.connect(lambda ok: self._page_chargee())
        self.web.urlChanged.connect(
            lambda url: self.barre_url.setText(url.toString()))

        self.liste = QListWidget()
        self.liste.setVisible(False)
        self.liste.itemClicked.connect(
            lambda item: self.cliquer(self.liste.row(item) + 1))

        separateur = QSplitter(Qt.Orientation.Horizontal)
        separateur.addWidget(self.web)
        separateur.addWidget(self.liste)
        separateur.setStretchFactor(0, 3)
        separateur.setStretchFactor(1, 1)
        self.separateur = separateur

        racine = QWidget()
        colonne = QVBoxLayout(racine)
        colonne.setContentsMargins(10, 10, 10, 10)

        haut = QHBoxLayout()
        retour = QPushButton("‹")
        retour.setObjectName("rond")
        retour.clicked.connect(self.web.back)
        self.barre_url = QLineEdit()
        self.barre_url.setPlaceholderText("Adresse ou recherche")
        self.barre_url.returnPressed.connect(
            lambda: self.naviguer(self.barre_url.text()))
        vue = QPushButton("☰")
        vue.setObjectName("rond")
        vue.clicked.connect(self.basculer_vue)
        haut.addWidget(retour)
        haut.addWidget(self.barre_url, 1)
        haut.addWidget(vue)
        colonne.addLayout(haut)
        colonne.addWidget(separateur, 1)

        ligne_statut = QHBoxLayout()
        self.statut = QLabel(
            "Agent actif. Dis « termine mon travail » ou « ouvre wikipedia.org ».")
        self.statut.setObjectName("statut")
        self.statut.setWordWrap(True)
        self.bouton_agent = QPushButton("● Agent")
        self.bouton_agent.setObjectName("agent")
        self.bouton_agent.clicked.connect(self._clic_agent)
        ligne_statut.addWidget(self.statut, 1)
        ligne_statut.addWidget(self.bouton_agent)
        colonne.addLayout(ligne_statut)

        bas = QHBoxLayout()
        self.commande = QLineEdit()
        self.commande.setPlaceholderText("Dis ou écris ta commande")
        self.commande.returnPressed.connect(self._envoyer)
        micro = QPushButton("🎤")
        micro.setObjectName("rond")
        micro.clicked.connect(self.ecouter)
        envoi = QPushButton("↑")
        envoi.setObjectName("envoi")
        envoi.clicked.connect(self._envoyer)
        bas.addWidget(self.commande, 1)
        bas.addWidget(micro)
        bas.addWidget(envoi)
        colonne.addLayout(bas)
        self.setCentralWidget(racine)

        self._icone_zone_notification()
        self.web.setUrl(QUrl(PAGE_DEPART))

    # ------------------------------------------------ agent permanent
    def _icone_zone_notification(self):
        pixmap = QPixmap(32, 32)
        pixmap.fill(Qt.GlobalColor.transparent)
        from PySide6.QtGui import QColor, QPainter
        peintre = QPainter(pixmap)
        peintre.setBrush(QColor("#007aff"))
        peintre.setPen(Qt.PenStyle.NoPen)
        peintre.drawEllipse(2, 2, 28, 28)
        peintre.end()
        self.icone = QSystemTrayIcon(QIcon(pixmap), self)
        self.icone.setToolTip("VIGIE — agent actif")
        menu = QMenu()
        ouvrir = QAction("Ouvrir VIGIE", self)
        ouvrir.triggered.connect(self._montrer)
        quitter = QAction("Quitter VIGIE", self)
        quitter.triggered.connect(self._quitter)
        menu.addAction(ouvrir)
        menu.addAction(quitter)
        self.icone.setContextMenu(menu)
        self.icone.activated.connect(
            lambda raison: self._montrer()
            if raison == QSystemTrayIcon.ActivationReason.Trigger else None)
        self.icone.show()

    def _montrer(self):
        self.show()
        self.raise_()
        self.activateWindow()

    def _quitter(self):
        self.quitter_vraiment = True
        QApplication.quit()

    def closeEvent(self, evenement):
        # Fermer ne tue pas l'agent : il reste dans la zone de notification.
        if self.quitter_vraiment or not QSystemTrayIcon.isSystemTrayAvailable():
            evenement.accept()
        else:
            evenement.ignore()
            self.hide()
            self.icone.showMessage(
                "VIGIE", "Agent toujours actif. Clic sur l'icône pour rouvrir.")

    def _cookie_ajoute(self, cookie):
        domaine = cookie.domain().lstrip(".")
        self.cookies[(domaine, bytes(cookie.name()).decode("utf-8", "replace"))] = \
            bytes(cookie.value()).decode("utf-8", "replace")

    def _entete_cookie_moodsync(self) -> str:
        hote = "moodsync.alwaysdata.net"
        paires = [f"{nom}={valeur}" for (domaine, nom), valeur
                  in self.cookies.items()
                  if hote == domaine or hote.endswith("." + domaine)]
        return "; ".join(paires)

    # ---------------------------------------------------------- navigation
    def naviguer(self, saisie: str):
        url = normaliser_url(saisie)
        if not url:
            self.dire("Adresse refusée.")
            return
        self.liste.setVisible(False)
        self.web.setVisible(True)
        self.web.setUrl(QUrl(url))

    def _page_chargee(self):
        self.barre_url.setText(self.web.url().toString())
        self.extraire()

    def extraire(self, apres=None):
        def recu(brut):
            try:
                data = json.loads(brut) if isinstance(brut, str) else {}
            except (TypeError, ValueError):
                data = {}
            self.elements = data.get("elements") or []
            self.liste.clear()
            for i, e in enumerate(self.elements):
                self.liste.addItem(f"[{i + 1}] {str(e.get('nom', ''))[:90]}")
            if data.get("captcha"):
                if self.boucle_active:
                    self.arreter_boucle("CAPTCHA : je m'arrête, à toi de le passer.")
                else:
                    self.statut.setText("⚠ CAPTCHA : à toi de le passer.")
            elif not self.boucle_active:
                self.statut.setText(
                    f"{data.get('titre', '')} — {len(self.elements)} éléments numérotés")
            if apres:
                apres()
        self.web.page().runJavaScript(JS_EXTRACTION, recu)

    def basculer_vue(self):
        if self.liste.isVisible():
            self.liste.setVisible(False)
        else:
            self.extraire(lambda: self.liste.setVisible(True))

    # --------------------------------------------------------------- actions
    def cliquer(self, ref: int, confirme: bool = False, apres=None):
        if ref < 1 or ref > len(self.elements):
            self.dire(f"Numéro {ref} absent.")
            if apres:
                apres()
            return
        nom = str(self.elements[ref - 1].get("nom", ""))
        if not confirme and action_irreversible(nom):
            reponse = QMessageBox.question(
                self, "Confirmer ?",
                f"« {nom} » peut être irréversible. Je clique ?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
            if reponse != QMessageBox.StandardButton.Yes:
                if self.boucle_active:
                    self.arreter_boucle("D'accord, je n'ai pas cliqué.")
                elif apres:
                    apres()
                return
        self.historique.append(f"clic [{ref}] {nom}")
        self.liste.setVisible(False)
        self.web.page().runJavaScript(js_cliquer(ref))
        self.statut.setText(f"Clic [{ref}] « {nom} »")
        QTimer.singleShot(1400, lambda: self.extraire(apres))

    def taper(self, ref: int, texte: str, entree: bool, apres=None):
        if ref < 1 or ref > len(self.elements):
            self.dire(f"Numéro {ref} absent.")
            if apres:
                apres()
            return
        if self.elements[ref - 1].get("type") == "password":
            self.dire("Champ mot de passe : je ne le remplis jamais.")
            if self.boucle_active:
                self.arreter_boucle("Mot de passe demandé : à toi.")
            elif apres:
                apres()
            return
        self.historique.append(f"tape « {texte} » dans [{ref}]")
        self.web.page().runJavaScript(js_taper(ref, texte, entree))
        self.statut.setText(f"Texte tapé dans [{ref}]")
        QTimer.singleShot(1400, lambda: self.extraire(apres))

    # ------------------------------------------------------- voix + routage
    def dire(self, texte: str):
        self.statut.setText(texte)
        self._parler(texte[:300])

    def _powershell(self, script: str, apres=None):
        """Voix Windows native (SAPI fr-FR si présent), aucun compte, aucune clé."""
        def travail():
            chemin = None
            try:
                with tempfile.NamedTemporaryFile(
                        "w", suffix=".ps1", delete=False,
                        encoding="utf-8-sig") as f:
                    f.write(script)
                    chemin = f.name
                drapeaux = getattr(subprocess, "CREATE_NO_WINDOW", 0)
                resultat = subprocess.run(
                    ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass",
                     "-File", chemin],
                    capture_output=True, text=True, timeout=30,
                    creationflags=drapeaux)
                sortie = (resultat.stdout or "").strip()
            except Exception:
                sortie = ""
            finally:
                if chemin:
                    try:
                        os.unlink(chemin)
                    except OSError:
                        pass
            if apres:
                apres(sortie)
        threading.Thread(target=travail, daemon=True).start()

    def _parler(self, texte: str):
        if sys.platform != "win32":
            return
        script = (
            "Add-Type -AssemblyName System.Speech\n"
            "$v = New-Object System.Speech.Synthesis.SpeechSynthesizer\n"
            "$fr = $v.GetInstalledVoices() | Where-Object "
            "{ $_.VoiceInfo.Culture.Name -like 'fr*' } | Select-Object -First 1\n"
            "if ($fr) { $v.SelectVoice($fr.VoiceInfo.Name) }\n"
            "$v.Speak('" + texte.replace("'", "''") + "')\n"
        )
        self._powershell(script)

    def ecouter(self):
        if sys.platform != "win32":
            self.dire("Voix disponible sous Windows seulement.")
            return
        self.statut.setText("Je t'écoute…")
        script = (
            "Add-Type -AssemblyName System.Speech\n"
            "$culture = [System.Globalization.CultureInfo]::GetCultureInfo('fr-FR')\n"
            "$r = New-Object System.Speech.Recognition.SpeechRecognitionEngine($culture)\n"
            "$r.LoadGrammar((New-Object System.Speech.Recognition.DictationGrammar))\n"
            "$r.SetInputToDefaultAudioDevice()\n"
            "$resultat = $r.Recognize([TimeSpan]::FromSeconds(8))\n"
            "if ($resultat) { Write-Output $resultat.Text }\n"
        )
        self._powershell(
            script,
            lambda dit: self.pont.voix_entendue.emit(dit)
            if dit else self.pont.voix_entendue.emit(""))

    def _envoyer(self):
        texte = self.commande.text()
        self.commande.clear()
        self.executer(texte)

    def _clic_agent(self):
        if self.boucle_active:
            self.arreter_boucle("Arrêté.")
        else:
            self.dire("Agent actif. Donne-moi un objectif, je m'en occupe.")

    def _maj_agent(self):
        self.bouton_agent.setText(
            f"● Étape {self.etape}" if self.boucle_active else "● Agent")
        self.bouton_agent.setObjectName(
            "agentActif" if self.boucle_active else "agent")
        self.bouton_agent.style().unpolish(self.bouton_agent)
        self.bouton_agent.style().polish(self.bouton_agent)

    def executer(self, texte_brut: str):
        texte = (texte_brut or "").strip()
        if not texte:
            return
        if est_arret(texte):
            self.arreter_boucle("Arrêté.")
            return
        route = routage.router(texte)["route"]
        if route == "calcul_terminal":
            try:
                self.dire(f"{texte} = {routage.calculer(texte):g}")
            except Exception:
                self.dire("Calcul refusé ou invalide.")
            return
        if route == "recherche_web":
            commande = routage.analyser_commande_vocale(texte)
            action = commande.get("action")
            if action == "naviguer" and len(texte.split()) <= 4:
                self.naviguer(commande["url"])
                return
            if action == "cliquer":
                self.cliquer(commande["ref"])
                return
            if action == "taper":
                self.taper(commande["ref"], commande["texte"], commande["entree"])
                return
            if action == "defiler":
                self.web.page().runJavaScript(
                    f"window.scrollBy(0,{commande['pixels']})",
                    lambda _: self.extraire())
                return
            if action == "lire":
                self.extraire(lambda: self.dire(
                    f"{self.web.title()}. {len(self.elements)} éléments. "
                    "Touche ☰ pour la liste."))
                return
            if action == "cliquer_nom" and len(texte.split()) <= 6:
                nom = commande["nom"].lower()
                for i, e in enumerate(self.elements):
                    if nom in str(e.get("nom", "")).lower():
                        self.cliquer(i + 1)
                        return
        self.lancer_boucle(texte)

    # ---------------------------------------------------------- boucle agent
    def lancer_boucle(self, objectif: str):
        self.objectif = objectif
        self.etape = 0
        self.boucle_active = True
        self.historique.clear()
        self._maj_agent()
        self.statut.setText(f"Je m'en occupe : {objectif}")
        self._etape_suivante()

    def arreter_boucle(self, message: str):
        self.boucle_active = False
        self._maj_agent()
        self.dire(message)

    def _etape_suivante(self):
        if not self.boucle_active:
            return
        if self.etape >= ETAPES_MAX:
            self.arreter_boucle("20 étapes faites, je m'arrête là. Dis-moi la suite.")
            return
        self.etape += 1
        self._maj_agent()
        self.extraire(
            lambda: self._demander_moodsync() if self.boucle_active else None)

    def _demander_moodsync(self):
        """Décision IA via MoodSync, zéro config : adresse par défaut,
        cookie de session seulement, clés côté serveur."""
        self.statut.setText(f"Étape {self.etape} : je réfléchis…")
        corps = json.dumps({
            "action": "decider",
            "commande": self.objectif,
            "etape": self.etape,
            "historique": self.historique[-10:],
            "url": self.web.url().toString(),
            "vue": vue_numerotee(self.elements),
        }).encode("utf-8")
        cookie = self._entete_cookie_moodsync()

        def travail():
            requete = urllib.request.Request(
                BASE_MOODSYNC + "/vigie_api.php", data=corps, method="POST",
                headers={"Content-Type": "application/json",
                         **({"Cookie": cookie} if cookie else {})})
            try:
                with urllib.request.urlopen(requete, timeout=40) as reponse:
                    self.pont.reponse_moodsync.emit(
                        reponse.status, reponse.read().decode("utf-8", "replace"))
            except urllib.error.HTTPError as erreur:
                self.pont.reponse_moodsync.emit(
                    erreur.code, erreur.read().decode("utf-8", "replace"))
            except Exception:
                self.pont.reponse_moodsync.emit(0, "")

        threading.Thread(target=travail, daemon=True).start()

    def _reponse_moodsync(self, code: int, reponse: str):
        if not self.boucle_active:
            return
        if code == 401:
            self.arreter_boucle(
                "Connecte-toi une fois à MoodSync ici, ensuite je travaille tout seul.")
            self.naviguer(BASE_MOODSYNC)
            return
        if code == 503:
            self.arreter_boucle("Clé IA pas encore mise côté serveur MoodSync.")
            return
        if code != 200:
            self.arreter_boucle(
                "MoodSync injoignable. Vérifie ta connexion, puis redis-moi."
                if code == 0 else f"Serveur MoodSync : erreur {code}.")
            return
        try:
            decision = valider_decision(json.loads(reponse))
        except (TypeError, ValueError):
            decision = {"action": "reponse", "reponse": "Pas de réponse."}
        action = decision["action"]
        if action == "cliquer":
            self.cliquer(decision["ref"], apres=self._etape_suivante)
        elif action == "naviguer":
            self.historique.append(f"ouvre {decision['url']}")
            self.naviguer(decision["url"])
            QTimer.singleShot(2200, self._etape_suivante)
        elif action == "taper":
            self.taper(decision["ref"], decision["texte"], decision["entree"],
                       apres=self._etape_suivante)
        else:
            self.arreter_boucle(decision.get("reponse", "Terminé."))


def main() -> int:
    app = QApplication(sys.argv)
    app.setApplicationName("VIGIE")
    app.setQuitOnLastWindowClosed(False)  # agent permanent en zone notification
    fenetre = Fenetre()
    fenetre.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())

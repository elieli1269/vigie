#!/usr/bin/env python3
"""VIGIE — navigateur sémantique pour agent IA, code original, stdlib seulement.

Principe (état de l'art 2025-2026 : Playwright MCP, browser-use, webpilot) :
page Chromium -> arbre d'accessibilité + éléments interactifs visibles ->
vue texte compacte numérotée [1] [2] ... -> actions typées click/type/scroll
par numéro, jamais de coordonnées devinées par le modèle.

Ici : aucun code tiers copié. Transport CDP (Chrome DevTools Protocol)
implémenté en bibliothèque standard Python (websocket RFC 6455 minimal).
"""
from __future__ import annotations

import base64
import hashlib
import ipaddress
import json
import os
import re
import socket
import struct
import subprocess
import sys
import time
import urllib.parse
import urllib.request
from dataclasses import dataclass, field

# ---------------------------------------------------------------- sécurité
MOTS_IRREVERSIBLES = (
    "payer", "acheter", "commander", "supprimer", "publier", "envoyer",
    "confirmer la commande", "valider le paiement", "delete", "pay now",
    "buy now", "place order", "publish", "send message",
)
HOTES_BLOQUES = {"localhost", "metadata.google.internal"}


def url_autorisee(url: str) -> tuple[bool, str]:
    """Anti-SSRF : http/https public seulement, pas de réseau privé."""
    p = urllib.parse.urlparse(url)
    if p.scheme not in ("http", "https"):
        return False, f"schéma refusé: {p.scheme or '(vide)'}"
    hote = (p.hostname or "").lower()
    if not hote or hote in HOTES_BLOQUES or hote.endswith(".local"):
        return False, f"hôte refusé: {hote}"
    try:
        ip = ipaddress.ip_address(hote)
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved:
            return False, f"IP non publique refusée: {hote}"
    except ValueError:
        pass  # nom de domaine, ok
    return True, "ok"


def action_irreversible(nom: str) -> bool:
    n = nom.lower()
    return any(m in n for m in MOTS_IRREVERSIBLES)


# ------------------------------------------------- websocket client minimal
class WebSocket:
    def __init__(self, url: str, timeout: float = 30.0):
        p = urllib.parse.urlparse(url)
        self.sock = socket.create_connection((p.hostname, p.port), timeout=timeout)
        self.sock.settimeout(timeout)
        cle = base64.b64encode(os.urandom(16)).decode()
        chemin = p.path + ("?" + p.query if p.query else "")
        req = (
            f"GET {chemin} HTTP/1.1\r\nHost: {p.hostname}:{p.port}\r\n"
            "Upgrade: websocket\r\nConnection: Upgrade\r\n"
            f"Sec-WebSocket-Key: {cle}\r\nSec-WebSocket-Version: 13\r\n\r\n"
        )
        self.sock.sendall(req.encode())
        reponse = b""
        while b"\r\n\r\n" not in reponse:
            morceau = self.sock.recv(4096)
            if not morceau:
                raise ConnectionError("handshake websocket interrompu")
            reponse += morceau
        if b" 101" not in reponse.split(b"\r\n", 1)[0]:
            raise ConnectionError(f"handshake refusé: {reponse[:200]!r}")
        self._reste = reponse.split(b"\r\n\r\n", 1)[1]

    def _lire_exact(self, n: int) -> bytes:
        data = self._reste
        self._reste = b""
        while len(data) < n:
            morceau = self.sock.recv(max(4096, n - len(data)))
            if not morceau:
                raise ConnectionError("websocket fermé")
            data += morceau
        self._reste = data[n:]
        return data[:n]

    def envoyer(self, texte: str) -> None:
        payload = texte.encode()
        masque = os.urandom(4)
        entete = bytearray([0x81])
        longueur = len(payload)
        if longueur < 126:
            entete.append(0x80 | longueur)
        elif longueur < 65536:
            entete.append(0x80 | 126)
            entete += struct.pack(">H", longueur)
        else:
            entete.append(0x80 | 127)
            entete += struct.pack(">Q", longueur)
        entete += masque
        masque_payload = bytes(b ^ masque[i % 4] for i, b in enumerate(payload))
        self.sock.sendall(bytes(entete) + masque_payload)

    def recevoir(self) -> str:
        morceaux: list[bytes] = []
        while True:
            b0, b1 = self._lire_exact(2)
            fin, opcode = b0 & 0x80, b0 & 0x0F
            longueur = b1 & 0x7F
            if longueur == 126:
                longueur = struct.unpack(">H", self._lire_exact(2))[0]
            elif longueur == 127:
                longueur = struct.unpack(">Q", self._lire_exact(8))[0]
            if b1 & 0x80:
                masque = self._lire_exact(4)
                data = bytes(
                    c ^ masque[i % 4] for i, c in enumerate(self._lire_exact(longueur))
                )
            else:
                data = self._lire_exact(longueur)
            if opcode == 0x9:  # ping -> pong
                continue
            if opcode == 0x8:
                raise ConnectionError("websocket fermé par le serveur")
            morceaux.append(data)
            if fin:
                return b"".join(morceaux).decode("utf-8", "replace")

    def fermer(self) -> None:
        try:
            self.sock.close()
        except OSError:
            pass


# ------------------------------------------------------------------- modèle
@dataclass
class Element:
    ref: int
    role: str
    nom: str
    x: float
    y: float
    largeur: float
    hauteur: float
    href: str = ""
    type_champ: str = ""
    valeur: str = ""

    def ligne(self) -> str:
        extra = f" -> {self.href}" if self.href else ""
        if self.type_champ:
            extra += f" (champ {self.type_champ})"
        return f"[{self.ref}] {self.role} « {self.nom[:90]} »{extra}"


@dataclass
class Vue:
    url: str
    titre: str
    elements: list[Element]
    texte: str
    html_octets: int
    captcha_probable: bool = False

    def compacte(self, max_elements: int = 80, max_texte: int = 2000) -> str:
        lignes = [f"URL: {self.url}", f"Titre: {self.titre}"]
        if self.captcha_probable:
            lignes.append("⚠ CAPTCHA probable : arrêt, humain requis.")
        lignes += [e.ligne() for e in self.elements[:max_elements]]
        if len(self.elements) > max_elements:
            lignes.append(f"… +{len(self.elements) - max_elements} éléments (scroll/recherche)")
        lignes.append("--- texte ---")
        lignes.append(self.texte[:max_texte])
        return "\n".join(lignes)

    @property
    def octets_compact(self) -> int:
        return len(self.compacte().encode())

    @property
    def compression(self) -> float:
        return self.html_octets / max(1, self.octets_compact)


JS_EXTRACTION = r"""
(() => {
  const visibles = [];
  const selecteur = 'a[href],button,input,textarea,select,[role="button"],[role="link"],[role="tab"],[role="menuitem"],[onclick]';
  const nomDe = (el) => (el.getAttribute('aria-label') || el.innerText || el.value ||
    el.placeholder || el.title || el.alt || '').replace(/\s+/g,' ').trim();
  const roleDe = (el) => el.getAttribute('role') ||
    ({A:'lien',BUTTON:'bouton',INPUT:'champ',TEXTAREA:'champ',SELECT:'liste'})[el.tagName] || el.tagName.toLowerCase();
  for (const el of document.querySelectorAll(selecteur)) {
    const r = el.getBoundingClientRect();
    const style = getComputedStyle(el);
    if (r.width < 2 || r.height < 2 || style.visibility === 'hidden' || style.display === 'none') continue;
    if (el.disabled) continue;
    const nom = nomDe(el);
    if (!nom && el.tagName !== 'INPUT') continue;
    el.setAttribute('data-vigie-ref', String(visibles.length + 1));
    visibles.push({role: roleDe(el), nom: nom || el.type || 'champ',
      x: r.x + r.width/2, y: r.y + r.height/2, largeur: r.width, hauteur: r.height,
      href: el.href || '', type_champ: el.type || '', valeur: (el.value||'').slice(0,80)});
    if (visibles.length >= 300) break;
  }
  const texte = (document.body ? document.body.innerText : '').replace(/\n{3,}/g,'\n\n').trim();
  return {url: location.href, titre: document.title, elements: visibles,
          texte: texte.slice(0, 20000), html_octets: document.documentElement.outerHTML.length,
          captcha: /captcha|je ne suis pas un robot|i am not a robot/i.test(document.body ? document.body.innerText.slice(0,4000) : '')};
})()
"""


class Vigie:
    """Une session navigateur. Actions typées seulement, audit JSONL optionnel."""

    def __init__(self, chrome: str | None = None, port: int = 0,
                 journal: str | None = None, autoriser_local: bool = False):
        self.autoriser_local = autoriser_local  # tests seulement, défaut sûr
        self.chrome = chrome or self._trouver_chrome()
        self.port = port or self._port_libre()
        self.journal = journal
        self.proc: subprocess.Popen | None = None
        self.ws: WebSocket | None = None
        self._id = 0
        self.vue_actuelle: Vue | None = None
        self.historique: list[str] = []

    @staticmethod
    def _port_libre() -> int:
        s = socket.socket()
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
        s.close()
        return port

    @staticmethod
    def _trouver_chrome() -> str:
        candidats = [
            os.environ.get("VIGIE_CHROME", ""),
            os.path.expanduser("~/.cache/ms-playwright/chromium_headless_shell-1260/"
                               "chrome-headless-shell-linux64/chrome-headless-shell"),
            os.path.expanduser("~/.cache/ms-playwright/chromium-1260/"
                               "chrome-linux64/chrome"),
            "/usr/bin/chromium", "/usr/bin/chromium-browser", "/usr/bin/google-chrome",
        ]
        for c in candidats:
            if c and os.path.isfile(c) and os.access(c, os.X_OK):
                return c
        raise FileNotFoundError("Chromium introuvable (définir VIGIE_CHROME)")

    def demarrer(self) -> None:
        args = [self.chrome, "--headless", "--disable-gpu", "--no-sandbox",
                f"--remote-debugging-port={self.port}",
                "--remote-debugging-address=127.0.0.1",
                "--window-size=1280,900"]
        proxy = os.environ.get("https_proxy") or os.environ.get("HTTPS_PROXY")
        if proxy:  # réseau d'entreprise/cloud : jamais journalisé
            args.append(f"--proxy-server={proxy}")
        args.append("about:blank")
        self.proc = subprocess.Popen(
            args,
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        limite = time.time() + 20
        while time.time() < limite:
            try:
                with urllib.request.urlopen(
                        f"http://127.0.0.1:{self.port}/json/list", timeout=2) as r:
                    cibles = json.load(r)
                page = next(c for c in cibles if c.get("type") == "page")
                self.ws = WebSocket(page["webSocketDebuggerUrl"])
                break
            except Exception:
                time.sleep(0.25)
        else:
            raise RuntimeError("Chromium n'a pas démarré (CDP injoignable)")
        self._cdp("Page.enable")
        self._cdp("Runtime.enable")
        self._cdp("Accessibility.enable")

    def arreter(self) -> None:
        if self.ws:
            self.ws.fermer()
        if self.proc:
            self.proc.terminate()
            try:
                self.proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self.proc.kill()

    def __enter__(self):
        self.demarrer()
        return self

    def __exit__(self, *exc):
        self.arreter()

    def _cdp(self, methode: str, params: dict | None = None) -> dict:
        assert self.ws is not None
        self._id += 1
        mon_id = self._id
        self.ws.envoyer(json.dumps({"id": mon_id, "method": methode,
                                    "params": params or {}}))
        while True:
            msg = json.loads(self.ws.recevoir())
            if msg.get("id") == mon_id:
                if "error" in msg:
                    raise RuntimeError(f"CDP {methode}: {msg['error']}")
                return msg.get("result", {})

    def _journaliser(self, action: str, detail: str) -> None:
        entree = {"t": time.strftime("%Y-%m-%dT%H:%M:%S"), "action": action,
                  "detail": detail[:300]}
        self.historique.append(f"{action}: {detail}")
        if self.journal:
            with open(self.journal, "a", encoding="utf-8") as f:
                f.write(json.dumps(entree, ensure_ascii=False) + "\n")

    # ------------------------------------------------------------ actions
    def naviguer(self, url: str, attendre: float = 12.0) -> Vue:
        if "://" not in url:
            url = "https://" + url
        ok, raison = url_autorisee(url)
        if not ok and not (self.autoriser_local
                           and urllib.parse.urlparse(url).hostname in
                           ("127.0.0.1", "localhost")):
            raise PermissionError(raison)
        self._cdp("Page.navigate", {"url": url})
        limite = time.time() + attendre
        while time.time() < limite:
            etat = self._evaluer("document.readyState")
            if etat == "complete":
                break
            time.sleep(0.3)
        time.sleep(0.6)  # laisser le JS de la page se poser
        self._journaliser("naviguer", url)
        return self.snapshot()

    def _evaluer(self, expression: str):
        r = self._cdp("Runtime.evaluate", {
            "expression": expression, "returnByValue": True, "awaitPromise": True})
        if "exceptionDetails" in r:
            raise RuntimeError(str(r["exceptionDetails"])[:300])
        return r.get("result", {}).get("value")

    def snapshot(self) -> Vue:
        data = self._evaluer(JS_EXTRACTION)
        elements = [Element(ref=i + 1, **e) for i, e in enumerate(data["elements"])]
        self.vue_actuelle = Vue(url=data["url"], titre=data["titre"],
                                elements=elements, texte=data["texte"],
                                html_octets=data["html_octets"],
                                captcha_probable=bool(data.get("captcha")))
        return self.vue_actuelle

    def arbre_accessibilite(self) -> list[dict]:
        """Arbre a11y natif Chromium (rôles/noms), complément du snapshot DOM."""
        r = self._cdp("Accessibility.getFullAXTree")
        noeuds = []
        for n in r.get("nodes", []):
            role = (n.get("role") or {}).get("value", "")
            nom = (n.get("name") or {}).get("value", "")
            if role and nom and not n.get("ignored"):
                noeuds.append({"role": role, "nom": nom})
        return noeuds

    def _element(self, ref: int) -> Element:
        if not self.vue_actuelle:
            raise RuntimeError("snapshot d'abord")
        for e in self.vue_actuelle.elements:
            if e.ref == ref:
                return e
        raise KeyError(f"ref [{ref}] absent de la vue actuelle (re-snapshot)")

    def cliquer(self, ref: int, confirme: bool = False) -> Vue | dict:
        e = self._element(ref)
        if action_irreversible(e.nom) and not confirme:
            self._journaliser("confirmation_requise", e.nom)
            return {"statut": "confirmation_requise", "element": e.ligne(),
                    "raison": "action potentiellement irréversible"}
        for type_evt in ("mousePressed", "mouseReleased"):
            self._cdp("Input.dispatchMouseEvent", {
                "type": type_evt, "x": e.x, "y": e.y, "button": "left",
                "clickCount": 1})
        time.sleep(1.2)
        self._journaliser("cliquer", e.ligne())
        return self.snapshot()

    def taper(self, ref: int, texte: str, entree: bool = False) -> Vue:
        e = self._element(ref)
        if e.type_champ == "password":
            raise PermissionError("champ mot de passe : jamais rempli par VIGIE")
        self.cliquer(ref, confirme=True)
        self._cdp("Input.insertText", {"text": texte})
        if entree:
            for type_evt in ("keyDown", "keyUp"):
                self._cdp("Input.dispatchKeyEvent", {
                    "type": type_evt, "key": "Enter", "code": "Enter",
                    "windowsVirtualKeyCode": 13, "text": "\r"})
            time.sleep(0.8)
            # repli : certains formulaires ignorent Entrée synthétique
            self._evaluer(
                f"(() => {{ const el = document.querySelector("
                f"'[data-vigie-ref=\"{ref}\"]');"
                f" if (el && el.form && location.href === {json.dumps(self.vue_actuelle.url)})"
                f" {{ el.form.requestSubmit ? el.form.requestSubmit() : el.form.submit(); }}"
                f" return true; }})()")
            time.sleep(1.2)
        self._journaliser("taper", f"[{ref}] {len(texte)} caractères")
        return self.snapshot()

    def defiler(self, pixels: int = 700) -> Vue:
        self._evaluer(f"window.scrollBy(0, {int(pixels)})")
        time.sleep(0.5)
        self._journaliser("defiler", str(pixels))
        return self.snapshot()

    def chercher_dans_page(self, mot: str) -> list[Element]:
        if not self.vue_actuelle:
            self.snapshot()
        m = mot.lower()
        return [e for e in self.vue_actuelle.elements if m in e.nom.lower()]

    def diff(self, avant: Vue, apres: Vue) -> dict:
        a = {(e.role, e.nom) for e in avant.elements}
        b = {(e.role, e.nom) for e in apres.elements}
        return {"apparus": sorted(b - a)[:20], "disparus": sorted(a - b)[:20],
                "url_changee": avant.url != apres.url}


def empreinte_vue(vue: Vue) -> str:
    brut = vue.url + "|" + "|".join(e.ligne() for e in vue.elements)
    return hashlib.sha256(brut.encode()).hexdigest()[:16]

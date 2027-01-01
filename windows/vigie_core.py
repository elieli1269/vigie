#!/usr/bin/env python3
"""VIGIE Windows — logique pure, sans Qt, testable partout.

Même principe que l'APK Android : page -> vue numérotée [1] [2] ... ->
actions typées, confirmation avant irréversible, mot de passe jamais
rempli, CAPTCHA = arrêt humain. AUCUNE clé API ici ni dans l'exe :
les clés vivent côté serveur MoodSync (~/private/.env), l'app n'envoie
que le cookie de session MoodSync d'Eri.
"""
from __future__ import annotations

import json
import re
import urllib.parse

BASE_MOODSYNC = "https://moodsync.alwaysdata.net"
PAGE_DEPART = "https://fr.wikipedia.org"
ETAPES_MAX = 20

MOTS_IRREVERSIBLES = (
    "payer", "acheter", "commander", "supprimer", "publier", "envoyer",
    "delete", "pay now", "buy now", "place order", "publish",
)


def action_irreversible(nom: str) -> bool:
    n = (nom or "").lower()
    return any(m in n for m in MOTS_IRREVERSIBLES)


def normaliser_url(saisie: str) -> str | None:
    """Adresse ou recherche -> URL http/https, sinon None (refusée)."""
    url = (saisie or "").strip()
    if not url:
        return None
    if re.match(r"^[a-zA-Z][a-zA-Z0-9+.-]*:", url) and not url.startswith(
            ("http://", "https://")):
        return None  # javascript:, file:, intent:... jamais, même en recherche
    if "://" not in url:
        if "." in url and " " not in url:
            url = "https://" + url
        else:
            url = "https://duckduckgo.com/?q=" + urllib.parse.quote_plus(url)
    if not (url.startswith("https://") or url.startswith("http://")):
        return None
    return url


def schema_autorise(url: str) -> bool:
    """http/https seulement (+ about:blank interne). file:, javascript:,
    intent: et tout le reste sont bloqués."""
    if url in ("about:blank", ""):
        return True
    return urllib.parse.urlparse(url).scheme in ("http", "https")


JS_EXTRACTION = r"""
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
    captcha: /captcha|je ne suis pas un robot/i.test(
      document.body ? document.body.innerText.slice(0,3000) : '')});
})()
"""


def js_cliquer(ref: int) -> str:
    return (
        f"window.__vigieEls[{ref - 1}] && "
        f"(window.__vigieEls[{ref - 1}].scrollIntoView({{block:'center'}}), "
        f"window.__vigieEls[{ref - 1}].click(), 'ok')"
    )


def js_taper(ref: int, texte: str, entree: bool) -> str:
    js_texte = json.dumps(texte, ensure_ascii=False)
    soumettre = (
        "if (el.form) el.form.requestSubmit ? el.form.requestSubmit()"
        " : el.form.submit();"
        if entree else ""
    )
    return (
        "(() => { const el = window.__vigieEls[%d]; if (!el) return 'absent';"
        " el.focus(); el.value = %s;"
        " el.dispatchEvent(new Event('input', {bubbles:true}));"
        " el.dispatchEvent(new Event('change', {bubbles:true}));"
        " %s return 'ok'; })()" % (ref - 1, js_texte, soumettre)
    )


def vue_numerotee(elements: list[dict], max_elements: int = 80) -> str:
    return "\n".join(
        f"[{i + 1}] {e.get('role', '')} {e.get('nom', '')}"
        for i, e in enumerate(elements[:max_elements])
    )


ACTIONS_DECISION = ("cliquer", "naviguer", "taper", "reponse", "termine")


def valider_decision(brut) -> dict:
    """Décision MoodSync validée : liste blanche, refs bornées, URL sûre.
    Toute décision douteuse devient une réponse texte, jamais une action."""
    if not isinstance(brut, dict):
        return {"action": "reponse", "reponse": "Pas de réponse."}
    action = brut.get("action")
    if action not in ACTIONS_DECISION:
        return {"action": "reponse",
                "reponse": str(brut.get("reponse") or "Pas de réponse.")[:1000]}
    if action in ("cliquer", "taper"):
        try:
            ref = int(brut.get("ref"))
        except (TypeError, ValueError):
            return {"action": "reponse", "reponse": "Numéro invalide."}
        if ref < 1 or ref > 200:
            return {"action": "reponse", "reponse": "Numéro invalide."}
        decision = {"action": action, "ref": ref}
        if action == "taper":
            decision["texte"] = str(brut.get("texte") or "")[:500]
            decision["entree"] = bool(brut.get("entree"))
        return decision
    if action == "naviguer":
        url = normaliser_url(str(brut.get("url") or ""))
        if not url:
            return {"action": "reponse", "reponse": "Adresse refusée."}
        return {"action": "naviguer", "url": url}
    return {"action": action,
            "reponse": str(brut.get("reponse") or "Terminé.")[:1000]}


def est_arret(texte: str) -> bool:
    return re.sub(r"[!.\s]+$", "", (texte or "").strip().lower()) in (
        "arrête", "arrete", "stop", "arrête tout", "stop tout")

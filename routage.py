#!/usr/bin/env python3
"""Routage ÉCLUSE-3 (3 routes d'Eri) + commandes vocales VIGIE.

ÉCLUSE-3 : calcul_terminal / reponse_directe / recherche_web.
Mesuré 2027-01-01 : éval 86,11 % (calcul 100, réponse 88,7, web 69,7),
TF-IDF 86,33 % — le modèle n'est PAS devant le classique, et son checkpoint
n'est pas disponible localement (non téléchargé avant arrêt Colab).
Donc ici : interface prête pour brancher le checkpoint, repli règles
transparent et étiqueté comme tel. Jamais présenté comme ÉCLUSE-3.
"""
from __future__ import annotations

import ast
import operator
import re

ROUTES = ("calcul_terminal", "reponse_directe", "recherche_web")

MOTS_WEB = ("cherche", "recherche", "sur internet", "sur le web", "actualit",
            "météo", "meteo", "prix de", "score", "en direct", "aujourd'hui",
            "ouvre", "va sur", "clique", "site", "page web", "navigue")
MOTS_CALCUL = ("combien font", "calcule", "calcul", "additionne", "multiplie")


def router(texte: str, checkpoint_ecluse: str | None = None) -> dict:
    """Retourne {route, moteur, confiance}. moteur dit honnêtement qui décide."""
    if checkpoint_ecluse:
        # Branchement prévu : charger ÉCLUSE-3 (JAX) et inférer.
        # Non implémenté tant que le checkpoint Drive n'existe pas.
        raise NotImplementedError(
            "checkpoint ÉCLUSE-3 fourni mais inférence locale non branchée")
    t = texte.lower().strip()
    if re.search(r"\d\s*[-+*/x×]\s*\d", t) or any(m in t for m in MOTS_CALCUL):
        return {"route": "calcul_terminal", "moteur": "regles_repli", "confiance": 0.9}
    if any(m in t for m in MOTS_WEB) or re.search(r"\b\w+\.(fr|com|net|org|io)\b", t):
        return {"route": "recherche_web", "moteur": "regles_repli", "confiance": 0.75}
    return {"route": "reponse_directe", "moteur": "regles_repli", "confiance": 0.6}


# ------------------------------------------------------------- calcul sûr
_OPS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul,
        ast.Div: operator.truediv, ast.Mod: operator.mod, ast.Pow: operator.pow,
        ast.USub: operator.neg, ast.UAdd: operator.pos}


def calculer(expression: str) -> float:
    """Calcul exact au terminal, AST whitelist, aucun eval."""
    expr = (expression.lower().replace("x", "*").replace("×", "*")
            .replace(",", "."))
    expr = re.sub(r"[^0-9.+\-*/%() ]", "", expr).strip()
    if not expr:
        raise ValueError("aucune expression calculable")

    def ev(noeud):
        if isinstance(noeud, ast.Expression):
            return ev(noeud.body)
        if isinstance(noeud, ast.Constant) and isinstance(noeud.value, (int, float)):
            return noeud.value
        if isinstance(noeud, ast.BinOp) and type(noeud.op) in _OPS:
            if isinstance(noeud.op, ast.Pow) and abs(ev(noeud.right)) > 100:
                raise ValueError("exposant trop grand")
            return _OPS[type(noeud.op)](ev(noeud.left), ev(noeud.right))
        if isinstance(noeud, ast.UnaryOp) and type(noeud.op) in _OPS:
            return _OPS[type(noeud.op)](ev(noeud.operand))
        raise ValueError("expression refusée")

    return ev(ast.parse(expr, mode="eval"))


# ------------------------------------------------------- commandes vocales
def analyser_commande_vocale(texte: str) -> dict:
    """FR parlé -> action typée VIGIE. Exemples :
    « ouvre wikipedia.org » / « clique sur 3 » / « clique sur Rechercher »
    « tape compression dans 2 » / « descends » / « lis la page »"""
    t = texte.strip()
    bas = t.lower()
    m = re.search(r"(?:ouvre|va sur|navigue vers)\s+(\S+)", bas)
    if m:
        return {"action": "naviguer", "url": m.group(1).strip(".,")}
    m = re.search(r"clique(?:r)? sur (?:le |la |l')?(\d+)\b", bas)
    if m:
        return {"action": "cliquer", "ref": int(m.group(1))}
    m = re.search(r"clique(?:r)? sur (.+)$", bas)
    if m:
        return {"action": "cliquer_nom", "nom": m.group(1).strip(" .")}
    m = re.search(r"(?:tape|écris|ecris)\s+(.+?)\s+dans (?:le |la )?(\d+)\b", bas)
    if m:
        return {"action": "taper", "texte": m.group(1), "ref": int(m.group(2)),
                "entree": "entrée" in bas or "entree" in bas or "valide" in bas}
    if any(mot in bas for mot in ("descends", "défile", "defile", "scroll")):
        return {"action": "defiler", "pixels": 700}
    if any(mot in bas for mot in ("remonte", "monte")):
        return {"action": "defiler", "pixels": -700}
    if any(mot in bas for mot in ("lis la page", "lis", "résume la page",
                                  "resume la page", "que vois-tu")):
        return {"action": "lire"}
    return {"action": "inconnue", "texte": t}

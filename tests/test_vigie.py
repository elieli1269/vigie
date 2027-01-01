import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from routage import analyser_commande_vocale, calculer, router
from vigie import action_irreversible, url_autorisee


class TestSecurite(unittest.TestCase):
    def test_url_publiques(self):
        self.assertTrue(url_autorisee("https://fr.wikipedia.org")[0])
        self.assertFalse(url_autorisee("file:///etc/passwd")[0])
        self.assertFalse(url_autorisee("http://127.0.0.1/admin")[0])
        self.assertFalse(url_autorisee("http://192.168.1.1/")[0])
        self.assertFalse(url_autorisee("javascript:alert(1)")[0])

    def test_irreversible(self):
        self.assertTrue(action_irreversible("Payer maintenant"))
        self.assertTrue(action_irreversible("Supprimer le compte"))
        self.assertFalse(action_irreversible("Lire la suite"))


class TestRoutage(unittest.TestCase):
    def test_trois_routes(self):
        self.assertEqual(router("combien font 12 x 8")["route"], "calcul_terminal")
        self.assertEqual(router("ouvre wikipedia.org")["route"], "recherche_web")
        self.assertEqual(router("dis bonjour")["route"], "reponse_directe")
        # repli étiqueté, jamais présenté comme ÉCLUSE-3
        self.assertEqual(router("dis bonjour")["moteur"], "regles_repli")

    def test_calcul_sur(self):
        self.assertEqual(calculer("12 x 8 + 4"), 100)
        self.assertEqual(calculer("(3+4)*2"), 14)
        with self.assertRaises(Exception):
            calculer("__import__('os')")

    def test_commandes_vocales(self):
        self.assertEqual(analyser_commande_vocale("ouvre example.com")["action"], "naviguer")
        self.assertEqual(analyser_commande_vocale("clique sur 3")["ref"], 3)
        c = analyser_commande_vocale("tape compression dans 2")
        self.assertEqual((c["action"], c["ref"]), ("taper", 2))
        self.assertEqual(analyser_commande_vocale("descends")["action"], "defiler")


if __name__ == "__main__":
    unittest.main()

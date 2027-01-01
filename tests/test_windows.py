import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "windows"))

from vigie_core import (  # noqa: E402
    action_irreversible, est_arret, js_taper, normaliser_url,
    schema_autorise, valider_decision, vue_numerotee,
)


class TestVigieWindows(unittest.TestCase):
    def test_url(self):
        self.assertEqual(normaliser_url("wikipedia.org"), "https://wikipedia.org")
        self.assertIn("duckduckgo.com", normaliser_url("compression sans perte"))
        self.assertIsNone(normaliser_url("javascript:alert(1)"))
        self.assertIsNone(normaliser_url(""))

    def test_schemas(self):
        self.assertTrue(schema_autorise("https://fr.wikipedia.org"))
        self.assertFalse(schema_autorise("file:///C:/secret.txt"))
        self.assertFalse(schema_autorise("javascript:alert(1)"))

    def test_irreversible_et_arret(self):
        self.assertTrue(action_irreversible("Payer maintenant"))
        self.assertFalse(action_irreversible("Lire la suite"))
        self.assertTrue(est_arret("Arrête !"))
        self.assertFalse(est_arret("ouvre wikipedia.org"))

    def test_decision_liste_blanche(self):
        self.assertEqual(valider_decision({"action": "cliquer", "ref": 3}),
                         {"action": "cliquer", "ref": 3})
        self.assertEqual(valider_decision({"action": "cliquer", "ref": 999})["action"],
                         "reponse")
        self.assertEqual(valider_decision({"action": "executer"})["action"], "reponse")
        self.assertEqual(valider_decision("nimporte")["action"], "reponse")
        self.assertEqual(
            valider_decision({"action": "naviguer", "url": "file:///etc/passwd"})["action"],
            "reponse")

    def test_vue_et_taper_echappe(self):
        vue = vue_numerotee([{"role": "lien", "nom": "Accueil"}])
        self.assertEqual(vue, "[1] lien Accueil")
        js = js_taper(2, 'a"; alert(1); "', True)
        self.assertIn('\\"', js)
        self.assertNotIn('el.value = a"', js)


if __name__ == "__main__":
    unittest.main()

import os,sys,unittest
sys.path.insert(0,os.path.join(os.path.dirname(__file__),'..','windows'))
from vigie_tokens import *
from vigie_core import vue_numerotee

def page(n=80):
    els=[{'role':'lien','nom':f'Article très intéressant numéro {i} avec un titre assez long','href':f'https://exemple.fr/a/{i}'} for i in range(n)]
    els += [{'role':'bouton','nom':'Créer un compte'},{'role':'lien','nom':'Boîte de réception mail'}]
    return els

class TestTokens(unittest.TestCase):
    def test_gain(self):
        els=page(); avant=vue_numerotee(els)+'\n'+('Texte page '*300)
        apres=vue_courte(els,'https://exemple.fr','Accueil',texte='Texte page '*300)
        print(f"\nTOKENS avant={estimer_tokens(avant)} apres={estimer_tokens(apres)} diff={estimer_tokens(diff_vue(els,els))}")
        self.assertLess(estimer_tokens(apres),estimer_tokens(avant)//3)
        self.assertEqual(diff_vue(els,els),'∅')
    def test_diff_cache_budget(self):
        els=page(5); els2=els+[{'role':'bouton','nom':'Valider'}]
        self.assertIn('+8B:Valider',diff_vue(els,els2))
        c=CacheVues(); self.assertFalse(c.get(els)[1]); self.assertTrue(c.get(els)[1])
        b=Budget(10); self.assertTrue(b.mesurer('x'*100)['depasse'])
    def test_regles_gardes(self):
        els=page(2)
        self.assertEqual(regle_locale('va voir mon mail',els)['action'],'cliquer')
        self.assertEqual(regle_locale('crée moi un compte MoodSync',els)['action'],'confirmation')
        self.assertEqual(regle_locale('crée moi un compte MoodSync',els,go_compte=True)['action'],'cliquer')
        self.assertEqual(garde_fou('x',{'nom':'Mot de passe','type':'password'})['action'],'stop_humain')
        self.assertEqual(regle_locale('x',els,captcha=True)['action'],'stop_humain')
        self.assertEqual(garde_fou('x',{'nom':'Payer'})['action'],'confirmation')
    def test_json_court(self):
        self.assertEqual(parser_decision_courte('{"a":"c","r":3}'),{'action':'cliquer','ref':3})
        self.assertEqual(parser_decision_courte('{"a":"c","r":999}')['action'],'reponse')
        self.assertLess(estimer_tokens(prompt_decision('crée un compte',vue_courte(page(5)))),220)
if __name__=='__main__': unittest.main()

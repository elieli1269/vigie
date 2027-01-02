#!/usr/bin/env python3
"""VIGIE économe en tokens: vue courte, diff, cache, règles locales.

Principe Skyvern-like sans vidéo: le modèle ne voit jamais HTML/capture,
seulement éléments numérotés tronqués, puis uniquement les changements.
Décision modèle = JSON court. Aucune clé ici.
"""
from __future__ import annotations
import hashlib, json, re
from dataclasses import dataclass, field

def estimer_tokens(texte: str) -> int:
    # Estimation prudente FR/EN ~3,5 caractères/token, min 1 si non vide.
    return max(1, round(len(texte)/3.5)) if texte else 0

ROLE={'lien':'L','link':'L','a':'L','bouton':'B','button':'B','champ':'C','input':'C','liste':'S','select':'S','tab':'T'}
def _court(s, n=34):
    s=re.sub(r'\s+',' ',str(s or '')).strip()
    return s[:n]

def vue_courte(elements, url='', titre='', max_elements=25, texte=''):
    lignes=[f"U:{_court(url,70)} T:{_court(titre,50)}"]
    for i,e in enumerate(elements[:max_elements],1):
        lignes.append(f"{i}{ROLE.get(str(e.get('role','')).lower(),'E')}:{_court(e.get('nom'))}")
    if texte:
        lignes.append('X:'+_court(texte,160))
    return '\n'.join(lignes)

def empreinte(elements,url=''):
    brut=url+'|'+'|'.join(f"{e.get('role')}:{e.get('nom')}:{e.get('href','')}" for e in elements)
    return hashlib.sha256(brut.encode()).hexdigest()[:16]

def diff_vue(avant, apres, url_avant='', url_apres=''):
    def cle(e): return (str(e.get('role','')),str(e.get('nom','')))
    a={cle(e):i+1 for i,e in enumerate(avant)}; b={cle(e):i+1 for i,e in enumerate(apres)}
    lignes=[]
    if url_avant!=url_apres: lignes.append(f"U:{_court(url_apres,70)}")
    for k,i in b.items():
        if k not in a: lignes.append(f"+{i}{ROLE.get(k[0].lower(),'E')}:{_court(k[1])}")
    for k,i in a.items():
        if k not in b: lignes.append(f"-{i}:{_court(k[1],30)}")
    return '\n'.join(lignes) or '∅'

@dataclass
class CacheVues:
    max_entrees:int=64
    vues:dict=field(default_factory=dict)
    def get(self,elements,url='',titre='',texte=''):
        h=empreinte(elements,url)
        if h in self.vues: return self.vues[h], True
        v=vue_courte(elements,url,titre,texte=texte)
        if len(self.vues)>=self.max_entrees: self.vues.pop(next(iter(self.vues)))
        self.vues[h]=v; return v, False

@dataclass
class Budget:
    max_par_etape:int=350
    total:int=0; etapes:int=0
    def mesurer(self,texte):
        t=estimer_tokens(texte); self.total+=t; self.etapes+=1
        return {'tokens_estimes':t,'total':self.total,'etapes':self.etapes,'depasse':t>self.max_par_etape}

IRREVERSIBLE=('payer','acheter','commander','supprimer','publier','envoyer','delete','pay','buy','publish','send')
COMPTE=('créer un compte','creer un compte','s\'inscrire','inscription','sign up','register')
def garde_fou(objectif, element=None, captcha=False, go_compte=False):
    if captcha: return {'action':'stop_humain','raison':'CAPTCHA'}
    nom=str((element or {}).get('nom','')).lower(); typ=str((element or {}).get('type','')).lower()
    if typ=='password': return {'action':'stop_humain','raison':'mot de passe jamais rempli'}
    if any(m in nom for m in COMPTE) and not go_compte:
        return {'action':'confirmation','raison':'création de compte: go explicite Eri requis'}
    if any(m in nom for m in IRREVERSIBLE):
        return {'action':'confirmation','raison':'action irréversible/envoi/paiement'}
    return None

def regle_locale(objectif, elements, captcha=False, go_compte=False):
    """Décisions sans modèle: clic exact, mail, inscription gardée."""
    if captcha: return {'action':'stop_humain','raison':'CAPTCHA','source':'regle'}
    o=(objectif or '').lower()
    cibles=[]
    if 'mail' in o or 'courriel' in o: cibles=['mail','courriel','messagerie','boîte de réception','inbox']
    if 'compte' in o: cibles += ['créer un compte','s\'inscrire','inscription','sign up']
    if 'connexion' in o or 'connecte' in o: cibles += ['se connecter','connexion','sign in','login']
    for i,e in enumerate(elements,1):
        nom=str(e.get('nom','')).lower()
        if any(c in nom for c in cibles):
            g=garde_fou(objectif,e,captcha,go_compte)
            if g: return {**g,'ref':i,'source':'regle'}
            return {'action':'cliquer','ref':i,'source':'regle'}
    return None

def prompt_decision(objectif, vue_ou_diff, historique_court=''):
    return (f"But:{_court(objectif,160)}\nHist:{_court(historique_court,160)}\n{vue_ou_diff}\n"
            'JSON seul: {"a":"c|n|t|f|r","r":num,"u":"url","x":"texte"} c=cliquer n=naviguer t=taper f=fin r=réponse')

def parser_decision_courte(brut):
    try:
        d=json.loads(brut) if isinstance(brut,str) else brut
    except Exception:
        return {'action':'reponse','reponse':'JSON invalide'}
    m={'c':'cliquer','n':'naviguer','t':'taper','f':'termine','r':'reponse'}
    a=m.get(d.get('a'))
    if not a: return {'action':'reponse','reponse':'action inconnue'}
    out={'action':a}
    if a in ('cliquer','taper'):
        try: out['ref']=int(d.get('r'))
        except Exception: return {'action':'reponse','reponse':'ref invalide'}
        if not 1<=out['ref']<=200: return {'action':'reponse','reponse':'ref hors bornes'}
    if a=='naviguer': out['url']=str(d.get('u') or '')[:300]
    if a=='taper': out['texte']=str(d.get('x') or '')[:300]
    if a in ('termine','reponse'): out['reponse']=str(d.get('x') or 'Terminé.')[:300]
    return out

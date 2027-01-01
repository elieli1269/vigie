# VIGIE — le navigateur qui clique pour Eri

Nouveau nom proposé (pas « semantic », pas « routing browser ») : **VIGIE**.
Elle regarde la page, numérote ce qui est cliquable, et agit par la voix.

## Ce que c'est
- **APK Android** (pas une version web), buildé par **GitHub Actions** :
  onglet Actions → artefact `vigie-apk` → `vigie-debug.apk` installable.
- Page WebView transformée en **vue texte numérotée** `[1] lien « … »`,
  `[2] bouton « … »` : toucher un numéro, ou dire « clique sur 3 »,
  « ouvre wikipedia.org », « tape compression dans 2 », « descends »,
  « lis la page ». Voix FR (reconnaissance + synthèse du téléphone).
- **Routage 3 routes** (périmètre d'Eri) : calculs terminal (exact, local),
  réponse directe, recherche web. Moteur actuel : règles de repli étiquetées.
  ÉCLUSE-3 (86,11 % éval, checkpoint pas encore sauvegardé) se branchera
  quand son checkpoint existera — on ne prétend pas qu'il tourne.
- **MoodSync = coffre à clés API seulement.** Aucune clé dans l'APK ni dans
  ce repo. L'app appelle `vigie_api.php` sur MoodSync avec la session
  MoodSync de l'utilisateur ; la clé vit dans `~/private/.env` côté serveur.
  Modèle serveur : `serveur-moodsync/vigie_api.php.exemple` — **non déployé**,
  déploiement seulement après feu vert explicite d'Eri pour ce fichier précis.

## Sécurité
- Confirmation avant action irréversible (payer, supprimer, publier, envoyer…).
- Champ mot de passe jamais rempli. Schémas `file:`, `intent:`, `javascript:` bloqués.
- Côté serveur : session authentifiée, liste blanche d'actions, limite de débit,
  clé jamais renvoyée au client.
- CAPTCHA détecté = arrêt, l'humain prend la main. Aucun contournement.

## Prototype de référence (Python, stdlib seulement)
`vigie.py` + `routage.py` : même principe en CDP/Chromium, arbre
d'accessibilité natif + éléments visibles numérotés, audit JSONL.
Tests : `python3 -m unittest discover -s tests -v`

## Limites honnêtes
- APK debug signé clé de debug : installable pour Eri, pas pour le Play Store.
- Canvas/jeux/div sans ARIA : vue numérotée pauvre, repli visuel à venir.
- L'IA de décision libre exige le serveur MoodSync déployé + session connectée ;
  sans lui, commandes locales seulement (ouvrir/cliquer/taper/calculer).
- ÉCLUSE-3 pas devant TF-IDF (86,11 vs 86,33 %) : routage règles en attendant mieux.

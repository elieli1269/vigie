# VIGIE — le navigateur qui clique pour Eri

Nouveau nom proposé (pas « semantic », pas « routing browser ») : **VIGIE**.
Elle regarde la page, numérote ce qui est cliquable, et agit par la voix.

## Zéro configuration (v0.2.0)
Eri n'a rien à régler : adresse MoodSync par défaut intégrée, agent démarré
tout seul au lancement, interface responsive pilules/boutons ronds.
Seule chose : se connecter une fois à MoodSync dans VIGIE (session), et la
clé IA mise par Eri lui-même côté serveur (voir plus bas). Jamais de clé
dans le chat ni dans l'APK ; toute clé exposée doit être supprimée/régénérée.

## Agent qui tourne tout le temps
Service de premier plan permanent (notification « Agent actif », redémarrage
automatique) + boucle autonome : objectif (« termine mon travail ») -> vue
numérotée -> décision MoodSync -> clic/frappe/navigation -> nouvelle vue,
20 étapes max, « arrête » stoppe, confirmation avant tout irréversible,
mot de passe jamais rempli, CAPTCHA = arrêt humain. Limite honnête : les
actions WebView exigent l'app visible ; en arrière-plan le service garde
l'agent vivant et l'objectif, la boucle reprend au retour.

## Ce que c'est
- **APK Android** (pas une version web), buildé par **GitHub Actions** :
  onglet Actions → artefact `vigie-apk` → `vigie-debug.apk` installable.
- **VIGIE.exe Windows** (`windows/vigie_windows.py`, PySide6/Chromium),
  buildé par **GitHub Actions** sur `windows-latest` : onglet Actions →
  artefact `vigie-exe` → `VIGIE.exe`, un seul fichier, zéro configuration.
  Même agent : vue numérotée, voix FR Windows native, agent permanent en
  zone de notification (fermer la fenêtre ne le tue pas, Quitter dans le
  menu de l'icône), clés côté serveur MoodSync seulement, jamais dans
  l'exe. Exe non signé : Windows SmartScreen peut avertir au 1er lancement.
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
  **Où Eri met la clé, en une phrase : dans `~/private/.env` sur MoodSync,
  ligne `GEMINI_API_KEY=...`, mise par lui-même, jamais envoyée à Muse.**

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

## Tokens extrêmement petits (2027-01-02)
`windows/vigie_tokens.py` : vue courte numérotée (25 éléments max, noms tronqués), diff seulement (+/-), cache d'empreintes, règles locales d'abord (mail/connexion/compte sans modèle), modèle seulement en JSON court `{"a":"c","r":3}`, budget tokens mesuré par étape. Mesuré sur page exemple 82 éléments + texte : **2 537 → 331 tokens estimés/étape**, diff inchangé = 1. Garde-fous : création de compte = go explicite, confirmation avant irréversible/envoi/paiement, mot de passe jamais rempli, CAPTCHA = stop humain, clés serveur seulement.

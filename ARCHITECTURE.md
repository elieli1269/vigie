# VIGIE — architecture et plan

## État de l'art retenu
- Arbre d'accessibilité + éléments interactifs numérotés, actions typées
  click/type/scroll par référence : approche Playwright MCP / browser-use /
  webpilot. Aucun code tiers copié, réécriture originale.
- Repli visuel (capture annotée) nécessaire pour canvas/jeux/div sans ARIA :
  pas encore implémenté, dit honnêtement.

## Flux
Voix/texte Eri -> routage 3 routes (calcul local exact / réponse / web)
-> si web : vue numérotée de la page -> parser local ou décision IA via
MoodSync -> action typée -> confirmation si irréversible -> nouvelle vue.

## MoodSync = coffre à clés seulement (correction d'Eri 2027-01-01)
- APK : aucune clé, seulement cookie de session MoodSync.
- Serveur : vigie_api.php (modèle non déployé), session authentifiée,
  clé dans ~/private/.env hors racine web, liste blanche, limite de débit.
- Déploiement : SSH clé seulement, après feu vert explicite d'Eri pour ce
  fichier précis, adaptation de la clé de session réelle, test connecté /
  non connecté. Ne touche pas aux 3 pages MoodSync existantes.

## APK via GitHub Actions
- Repo elieli1269/vigie, workflow .github/workflows/build-apk.yml
- push main ou lancement manuel -> tests Python -> assembleDebug ->
  artefact vigie-apk (vigie-debug.apk installable, signé clé debug).
- Play Store / release signée : plus tard, clé de signature à créer par Eri.

## Preuves locales (2027-01-01)
- 5 tests unitaires verts (sécurité URL, irréversible, routage, calcul, voix).
- Chromium CDP réel sur pages HTTP locales : snapshot numéroté, frappe +
  Entrée -> page résultats, clic lien -> navigation, clic Payer bloqué
  en confirmation_requise, arbre a11y natif lu.
- Internet direct depuis le Chromium cloud : bloqué (page d'erreur),
  donc pas de test example.com/Wikipedia depuis ici. Sur le téléphone
  d'Eri, la WebView utilise son réseau normal.
- Aucune clé détectée dans le code (grep).

## Ce qu'il faut d'Eri
1. Valider le nom VIGIE (ou en choisir un autre).
2. Créer/approuver : repo public vide elieli1269/vigie (l'app GitHub ne
   peut pas créer de repo, 403 prouvé), puis approuver la carte de push.
3. Après build vert : télécharger l'artefact APK, installer sur son téléphone,
   tester voix + clics, envoyer capture si ça casse.
4. Feu vert explicite séparé avant tout déploiement MoodSync du modèle serveur.

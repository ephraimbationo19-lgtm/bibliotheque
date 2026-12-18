# Gestionnaire de bibliothèque

Application web autonome en Python (bibliothèque standard uniquement) avec base SQLite.
Aucun paquet à installer.

## Lancer

```bash
cd bibliotheque
python3 app.py
```

Ouvrir ensuite <http://127.0.0.1:8000>.
La base `bibliotheque.db` est créée automatiquement au premier lancement.

## Installer comme application (PWA)

Dans Chrome ou Edge, ouvrir <http://127.0.0.1:8000>, puis utiliser le menu
**« Installer l'application »** (ou l'icône d'installation dans la barre d'adresse).
L'application s'ouvre ensuite sans navigateur, comme un logiciel installé.

Fichiers concernés : `manifest.webmanifest`, `sw.js`, `icon-192.png`, `icon-512.png`.
Le service worker met les pages visitées en cache : l'application reste consultable
hors ligne, mais les données saisies hors ligne ne sont pas synchronisées.

> Le installateur PWA exige un contexte sécurisé : `localhost` convient.
> Pour installer depuis un téléphone sur le réseau local, il faut servir l'app en HTTPS.

## Fonctionnalités

- **Livres** : ajout, modification, suppression, recherche (titre/auteur/ISBN/catégorie), suivi des exemplaires disponibles.
- **Adhérents** : ajout, modification, suppression, recherche, coordonnées, date d'adhésion.
- **Prêts & retours** : création d'un prêt, retour avec calcul automatique des pénalités de retard, prolongation de 7 jours (max 2), filtres (tous / en cours / en retard / rendus).
- **Tableau de bord** : indicateurs et activité récente.
- **Export CSV** : livres, adhérents, prêts (compatible Excel, encodage UTF-8 avec BOM).

## Réglages

En tête de `app.py` :

- `TARIF_RETARD_JOUR = 200` — pénalité par jour de retard (FCFA).
- `JOURS_PRET = 14` — durée par défaut d'un prêt.
- `MAX_PROLONGATIONS = 2` — nombre maximal de prolongations.
- `PORT = 8000` — port d'écoute.

## Notes

- Les suppressions sont protégées : un livre encore prêté ne peut pas être supprimé.
- Les données sont stockées dans `bibliotheque.db` (SQLite). Sauvegardez ce fichier pour conserver vos données.
- Pour un accès multi-utilisateurs, il faudrait ajouter une authentification (non incluse ici).
- `test_smoke.py` vérifie les principaux parcours sur une base temporaire : `python3 test_smoke.py`.
- `make_icons.py` régénère les icônes si besoin : `python3 make_icons.py`.

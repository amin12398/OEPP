# SmartFlow AI : démo commerciale

Page unique (`index.html`) qui simule un assistant WhatsApp pour agence immobilière :
le téléphone du client d'un côté, la fiche prospect de l'agence de l'autre.

La page s'ouvre sur une conversation vide : c'est vous qui écrivez en premier.

- **Quatre conversations préécrites** (acheteur et vendeur en français, locataire en darija, vendeuse en anglais) : fonctionnent sans IA.
- **Messages libres** : l'IA répond en direct, uniquement quand la page est ouverte
  comme artifact sur claude.ai (capacité `sample`). Ouverte en local, la page
  n'offre que les conversations préécrites.
- **Suivi** : filtres, raisons du score, prochaine action, statut des relances, demandes en attente et traitées.
- **Présentation** : voir `PRESENTATION-2-MIN.md`.
- **Personnalisation** : nom de l'agence et liste de biens modifiables en bas de page.

Ce n'est pas le produit : aucun numéro WhatsApp n'est connecté, et tout reste
dans le navigateur (`localStorage`). Indépendant de SOS Live.

# SmartFlow AI : démo commerciale

Page unique (`index.html`) qui simule un assistant WhatsApp pour agence immobilière :
le téléphone du client d'un côté, la fiche prospect de l'agence de l'autre.

La page s'ouvre sur une conversation vide : c'est vous qui écrivez en premier.

- **Trois conversations préécrites** (français, darija, anglais) : fonctionnent sans IA.
- **Messages libres** : l'IA répond en direct, uniquement quand la page est ouverte
  comme artifact sur claude.ai (capacité `sample`). Ouverte en local, la page
  n'offre que les conversations préécrites.
- **Personnalisation** : nom de l'agence et liste de biens modifiables en bas de page.

Ce n'est pas le produit : aucun numéro WhatsApp n'est connecté, et tout reste
dans le navigateur (`localStorage`). Indépendant de SOS Live.

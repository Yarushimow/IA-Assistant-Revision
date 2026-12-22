---
title: Assistant de révision IA
emoji: 🧠
colorFrom: indigo
colorTo: blue
sdk: gradio
sdk_version: 6.32.0
python_version: "3.12"
app_file: src/app_gradio.py
pinned: false
license: mit
short_description: RAG sur mes fiches de révision EFREI (e5 + Gemini)
---

# Assistant de révision IA – EFREI P2-PLUS

Un assistant qui répond à mes questions de cours **à partir de mes propres fiches de révision** : il retrouve les passages pertinents, puis un LLM rédige la réponse en citant la fiche et la section d'où elle vient. Un classifieur entraîné par moi devine aussi la matière d'une question. L'assistant est utilisable en ligne de commande, par une **API web**, depuis **mon site de révision** et dans une **interface Gradio**.

> Projet perso de Yoan DAI (EFREI Paris, P2-PLUS). Version actuelle : **v4, l'assistant est en ligne**.

**🚀 Essayer la démo : [huggingface.co/spaces/Yarushimow/assistant-revision](https://huggingface.co/spaces/Yarushimow/assistant-revision)** (gratuit, sans inscription ; le Space s'endort quand personne ne l'utilise, la première question peut prendre 1 à 3 minutes). L'assistant est aussi intégré à mon site de révision : [yarushimow.github.io/P2-PLUS/assistant](https://yarushimow.github.io/P2-PLUS/assistant/).

## Démo

```
$ python src/rag.py --gemini "Qu'est-ce qu'une bascule JK ?"

RÉPONSE (gemini) :
D'après tes fiches, le fonctionnement d'une bascule JK est défini par son comportement au front actif :

| J | K | Q(t+Δt) | Fonction    |
|---|---|---------|-------------|
| 0 | 0 | Q(t)    | M (mémoire) |
| 0 | 1 | 0       | R (reset)   |
| 1 | 0 | 1       | S (set)     |
| 1 | 1 | Q̄(t)    | T (toggle)  |
...
[Extrait 1, Extrait 2]

SOURCES :
  TE302_systemes_numeriques.md › Bascule JK
  TE302_systemes_numeriques.md › Montage diviseur de fréquence (toggle)
```

Et quand la réponse n'est pas dans mes fiches, il le dit au lieu d'inventer :

```
$ python src/rag.py --gemini "Quelles sont les 7 couches du modèle OSI ?"
Je ne trouve pas la réponse dans tes fiches.
```

## Pourquoi ce projet

Je fais une fiche par matière avant chaque contrôle. Quand je révise, je perds du temps à retrouver « où était la formule de Bayes » ou « comment on supprime dans une liste circulaire ». L'objectif : poser la question en langage naturel et obtenir une réponse fiable, tirée de **mes** fiches et de **mon** cours.

## Comment ça marche (architecture RAG)

**R**etrieval-**A**ugmented **G**eneration : on cherche d'abord, on rédige ensuite.

1. **Chargement et découpage** : les 7 fiches Markdown de `data/fiches/` sont coupées par section, puis par paragraphes (800 caractères max) → 260 passages.
2. **Embeddings** : chaque passage (titre de section + texte) devient un vecteur de 768 dimensions avec `multilingual-e5-base`, un modèle entraîné pour la **recherche asymétrique** (question courte → passage long) : les passages sont préfixés par `passage: ` et les questions par `query: `. L'index est sauvegardé sur disque avec une empreinte SHA-256 des textes et du modèle : il n'est recalculé que si une fiche ou le modèle change.
3. **Recherche (R)** : la question devient un vecteur ; on garde les 3 passages les plus proches (similarité cosinus), avec **une seule place par section**.
4. **Augmentation (A)** : ces 3 passages, étiquetés `[Extrait n — fiche › section]`, sont placés dans le prompt avec la question.
5. **Génération (G)** : un LLM rédige la réponse en suivant des consignes « system » : utiliser **uniquement** les extraits, recopier les informations utiles, citer les extraits, et répondre « Je ne trouve pas » si la réponse n'y est pas.

Deux LLM sont branchés derrière une seule fonction `generer()` :
- **Gemini** (API Google, en ligne) : avec `--gemini`, et bascule automatique sur un modèle de secours si le serveur est surchargé (erreur 503) ;
- **Mistral 7B** (via Ollama, **en local** sur ma carte graphique) : gratuit, privé, fonctionne sans Internet.

**Classifieur de matière** (`src/classifieur.py`) : une régression logistique (scikit-learn) entraînée par moi pour deviner la matière d'une question parmi les 7.

**Trois portes d'entrée, un seul cœur** (v4) : la ligne de commande, l'API et l'interface Gradio appellent toutes la même fonction `repondre()`.

```
Site P2-PLUS (page « Assistant IA ») ──client Gradio──▶ Interface Gradio (src/app_gradio.py), en ligne ──┐
Page de test web/assistant.html ──fetch──▶ API FastAPI (src/api.py), en local ───────────────────────────┼──▶ repondre() : recherche e5 → prompt → Gemini / Mistral
Ligne de commande (src/rag.py) ──────────────────────────────────────────────────────────────────────────┘
```

## Résultats

### v4 : de script Python à service web

**Une API web** (`src/api.py`, FastAPI) : `GET /question?q=...&fournisseur=gemini` renvoie la réponse et les sources en JSON. Les fiches et l'index sont chargés **une seule fois**, au démarrage du serveur, et la documentation interactive est générée automatiquement sur `/docs`. L'API a été pensée pour **échouer proprement** :

| Situation | Réponse de l'API |
|---|---|
| Question normale | **200**, avec la réponse et les 3 sources |
| Fournisseur inconnu | **400**, avec un message qui dit comment corriger |
| Question hors des fiches | **200**, « Je ne trouve pas la réponse dans tes fiches. » |
| Modèle Gemini surchargé | bascule automatique sur le modèle suivant |
| Aucun modèle disponible | **503**, « réessaie dans quelques instants » |

**Un vrai bug trouvé en route.** L'API restait parfois bloquée plus de 2 minutes. En isolant le problème (l'API ou Gemini ?), puis en testant chaque modèle avec une limite de temps (`src/diagnostic_gemini.py`), j'ai découvert que **le modèle de secours n'existait plus** : il renvoyait une erreur 404 que le code n'attrapait même pas. Correction : une liste de 4 modèles **testés**, un timeout de 30 s, 2 essais par modèle, et une exception à moi (`GeminiIndisponible`) que l'API transforme en 503.

**Intégration à mon site de révision** ([P2-PLUS](https://yarushimow.github.io/P2-PLUS/), MkDocs Material) : une page « Assistant IA » appelle l'API avec `fetch`, transforme la réponse Markdown en HTML (les tableaux prennent le style du site, en mode clair comme en sombre), masque les sources quand l'assistant n'a rien trouvé, et affiche un message clair si l'API ne répond pas. Le composant a d'abord été testé seul (`web/assistant.html`) avant d'être intégré. Côté API, le **CORS** autorise le navigateur à lire les réponses.

**Une interface Gradio, en ligne** (`src/app_gradio.py`) : une démo qu'on peut essayer sans rien installer, qui expose aussi une route d'API (`/question`). Elle tourne sur un **Space Hugging Face** : les Spaces Docker (FastAPI) y sont devenus payants, mais un Space Gradio sur **ZeroGPU** reste gratuit. La clé Gemini y est un **secret** du serveur : elle n'apparaît ni dans le code ni chez les visiteurs. Le même dépôt Git est envoyé vers GitHub (`origin`) et vers le Space (`hf`). Mon site appelle maintenant le Space avec le client JavaScript de Gradio, chargé seulement à la première question : la page fonctionne partout, sans mon PC.

**Un bug qui n'existait qu'en production.** En ligne, l'assistant répondait « Je ne trouve pas » même à « Qu'est-ce qu'une bascule JK ? ». Le RAG a bien réagi (il n'a rien inventé), mais quelque chose cassait la recherche. Un `print` de diagnostic dans les logs du Space a montré des scores **tous à 0,0** : le vecteur de la question était nul. Cause : ZeroGPU « emballe » pour le GPU le modèle e5 après le calcul de l'index (ligne `ZeroGPU tensors packing 1.11G`), et en dehors d'une fonction `@spaces.GPU`, ce modèle ne calcule plus rien. Correction : forcer le processeur quand la variable `SPACE_ID` existe. Encoder une question sur le processeur est instantané, et le quota de GPU gratuit reste intact.

### v3 : un classifieur de matière, entraîné par moi

**Apprentissage supervisé** : le modèle est entraîné sur les **260 passages** de mes fiches, chacun étiqueté par sa fiche (des données étiquetées « gratuitement »), et testé sur les **40 questions** du jeu de test de la v2, qu'il n'a jamais vues. La difficulté : il apprend sur des passages de cours, mais doit reconnaître des questions courtes, écrites autrement.

| Modèle | Précision globale | Probas (SM301) | FDPV (SM302) | Linux (TI307) |
|---|---|---|---|---|
| Au hasard (référence) | 14 % | | | |
| Toujours « Linux » (référence) | 12 % | | | |
| TF-IDF + régression logistique | 42 % | | | |
| + rééquilibrage des classes | 78 % | 43 % | 40 % | 100 % |
| + suppression des mots vides | 82 % | 57 % | 40 % | 100 % |
| **Embeddings e5 + régression logistique** | **88 %** | 57 % | **100 %** | 80 % |

**Ce que la matrice de confusion et l'analyse des poids m'ont appris :**
- **Le déséquilibre des données coûtait 36 points** : Linux avait 73 passages, les probas seulement 16. Avec `class_weight="balanced"`, le modèle ne répond plus « Linux » dès qu'il hésite.
- **Le 78 % global cachait 40 % sur les deux matières de maths.** En regardant les poids de la régression logistique, « Comment calculer la variance ? » partait vers Linux parce que le mot « variance » pesait +0,15 et le mot « la » +0,63 : mes fiches de maths sont pleines de formules que TF-IDF ne sait pas lire.
- **Les embeddings e5 de la v2, réutilisés comme entrée du classifieur**, font passer FDPV de 40 % à 100 % : comprendre le sens bat compter les mots. Les erreurs restantes sont « raisonnables » (probas confondues avec FDPV), mais Linux recule de 100 % à 80 % : un gain global peut cacher un recul sur une classe.

### v2 : une évaluation honnête de la recherche

Le mini-jeu de la v0 (12 questions) avait servi à **prendre mes décisions** : son score était donc trop optimiste. Pour la v2, j'ai écrit un **jeu de test séparé** de 40 nouvelles questions (`data/questions_test.json`), réparties sur les 7 fiches, faciles, moyennes et difficiles, sans regarder les résultats de la recherche. Une réponse compte si un passage de la **bonne fiche** et d'une **section acceptée** arrive dans le top 3 : c'est le **recall@3** (`src/evaluation.py`).

| Méthode | recall@3 | Facile | Moyen | Difficile |
|---|---|---|---|---|
| MPNet (référence) | 75 % | 12/12 | 10/14 | 8/14 |
| MPNet + une place par section | 75 % | 12/12 | 10/14 | 8/14 |
| e5, modèle conçu pour la recherche | 82 % | 12/12 | 11/14 | 10/14 |
| **e5 + une place par section** | **85 %** | 12/12 | 12/14 | 10/14 |

Le choix du modèle compte le plus (+7 points). « Une place par section » ne sert à rien seule, mais aide une fois combinée au bon modèle (+3 points).

### v1 : la génération, et le problème des hallucinations

Sans RAG, Mistral 7B répond à « Qu'est-ce qu'une bascule JK ? » avec assurance… et **0 ligne juste sur 4** dans la table de vérité. Avec le RAG, il retrouve les bons comportements, et Gemini recopie la table complète en citant ses sources.

Comparaison sur 4 questions (`src/comparer_llm.py`), mêmes extraits et mêmes consignes, seul le LLM change :

| Question | Mistral 7B (local) | Gemini (en ligne) |
|---|---|---|
| Bascule JK | juste, mais incomplète | ✅ table complète, sources citées |
| Formule de Bayes | formule juste, mais citation d'un extrait qui n'existe pas | juste, mais sans formule (absente de l'extrait trouvé) |
| `umask` (recherche ratée) | répond de mémoire, avec un exemple faux | ✅ « Je ne trouve pas » |
| Modèle OSI (absent des fiches) | ❌ invente 7 couches, dont 2 qui n'existent pas | ✅ « Je ne trouve pas » |
| **Réponses avec invention** | **3 sur 4** | **0 sur 4** |

Un RAG ne peut pas être meilleur que sa recherche : c'est ce qui a motivé la v2.

### v0 : la recherche, mesurée avant d'être améliorée

Un mini-jeu de 12 questions (`src/test_questions.py`, devenu mon jeu de développement), en corrigeant **une seule chose à la fois** : de 3/10 (MiniLM) à 8/12 (MPNet), en passant par un test plus juste et un nettoyage des données (des commentaires shell `# umask 022` étaient pris pour des titres de section).

## Limites connues

- **Recherche** : 6 questions sur 40 ratent encore la bonne section, surtout quand la question ne reprend aucun mot de la fiche ou parle de formules.
- **Classifieur** : probas et FDPV restent parfois confondues ; il n'est pas encore branché dans la recherche (prochaine étape possible : restreindre la recherche à la matière prédite).
- **Jeu de test** : 40 questions, donc une question vaut 2,5 points ; les sections acceptées ont été choisies par moi.
- **Mistral 7B en local** : invente souvent malgré les consignes ; ses réponses sont à vérifier.
- **Gemini** : dépend des serveurs de Google (erreurs 503 aux heures de pointe, quotas du niveau gratuit).
- **Démo en ligne** : le Space gratuit s'endort quand il n'est pas utilisé ; à son réveil, il retélécharge le modèle e5 (1,1 Go) et recalcule l'index (1 à 3 minutes). Quand les modèles Gemini sont saturés (erreurs 503 et 504), une réponse peut prendre jusqu'à une minute : la bascule de secours fonctionne, mais attend avant de changer de modèle. Piste : échouer plus vite (moins d'essais, délai plus court), à mesurer avant et après.
- **API FastAPI** : elle reste un outil local (avec Ollama) ; son CORS accepte toutes les origines.

## Ce que j'ai appris

- **Un embedding capte le sens, mais pas toujours celui qu'on croit.** Mon premier modèle trouvait « une pile est une structure LIFO » plus proche de « une pile électrique fournit du courant » que de sa propre définition.
- **Mesurer avant d'améliorer, et séparer développement et test.** Un jeu de questions qui a servi à prendre des décisions donne un score trop optimiste.
- **Toujours regarder ses données brutes**, et leur répartition : un export avait créé de faux titres de section, et un déséquilibre entre matières coûtait 36 points au classifieur.
- **Un LLM peut se tromper avec assurance.** Le RAG et la consigne « dis-le si tu ne sais pas » rendent les réponses vérifiables, mais leur qualité dépend d'abord de la recherche.
- **Un chiffre global ne suffit pas.** 78 % de précision cachait 40 % sur les matières de maths : il faut toujours regarder le détail par classe et comprendre **pourquoi** le modèle se trompe.
- **Un plan B jamais testé n'est pas un plan B.** Mon modèle de secours était retiré depuis le début, et personne ne l'avait remarqué. Un service doit aussi échouer proprement : un timeout sur chaque appel réseau, des codes HTTP clairs, des messages utiles.
- **Diagnostiquer avant de corriger.** Isoler la pièce qui bloque, rendre l'erreur visible, lire un Traceback de bas en haut.
- **Ce qui marche en local peut casser en production.** Rendre visible ce qui est caché (les sources masquées, les scores), formuler une hypothèse, la vérifier, puis corriger. Et vérifier que le serveur tourne bien la nouvelle version (la date de démarrage dans les logs).
- **Vérifier les conditions d'un service gratuit le jour J** : elles changent (les Spaces Docker sont devenus payants entre la conception et la mise en ligne).

## Lancer le projet

```bash
python -m venv .venv
.venv\Scripts\activate        # Windows (source .venv/bin/activate sur Linux/Mac)
pip install -r requirements.txt

# Recherche
python src/search.py "comment supprimer une cellule dans une liste circulaire ?"
python src/evaluation.py                                       # recall@3 sur le jeu de test (40 questions)

# RAG
python src/rag.py "Qu'est-ce qu'une bascule JK ?"             # Mistral 7B en local (Ollama)
python src/rag.py --gemini "Qu'est-ce qu'une bascule JK ?"    # Gemini en ligne
python src/comparer_llm.py                                     # compare les deux

# Classifieur de matière
python src/classifieur.py                                      # entraîne et compare les 3 modèles

# Service web (v4)
uvicorn api:app --reload --app-dir src                         # API → http://127.0.0.1:8000/docs
python src/app_gradio.py                                       # interface Gradio → http://127.0.0.1:7860
```

Avec l'API lancée, la page de test `web/assistant.html` s'ouvre directement dans le navigateur.

- **Ollama** : installer [Ollama](https://ollama.com), puis `ollama pull mistral`.
- **Gemini** : créer une clé gratuite sur Google AI Studio et l'ajouter dans un fichier `.env` à la racine : `GEMINI_API_KEY=...`. Ce fichier est ignoré par Git.

Le premier lancement télécharge le modèle d'embeddings (environ 1,1 Go) et construit l'index ; les suivants sont rapides.

## Données

`data/fiches/` contient mes 7 fiches de révision personnelles : structures de données, Linux, systèmes numériques, physique moderne, fonctions de plusieurs variables, probabilités, électrostatique. `data/questions_test.json` contient le jeu de test. Les supports de cours des enseignants ne sont pas inclus.

## Feuille de route

- [x] v0 – Recherche sémantique en ligne de commande, avec mini-jeu de test
- [x] v1 – Réponse rédigée par un LLM (RAG) avec citation des sources, Gemini et Mistral 7B en local
- [x] v2 – Évaluation sur un jeu de test de 40 questions (recall@3) et amélioration de la recherche : 75 % → 85 %
- [x] v3 – Classifieur de matière entraîné (scikit-learn) : 42 % → 88 % de précision
- [x] v4 – L'assistant devient un service web, en ligne
  - [x] API FastAPI (codes 200 / 400 / 503, modèles de secours testés, timeout)
  - [x] Intégration à mon site de révision P2-PLUS
  - [x] Interface Gradio (démo + API)
  - [x] Mise en ligne publique sur Hugging Face Spaces (ZeroGPU, gratuit)
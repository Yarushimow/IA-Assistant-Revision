"""Étape 2 : embeddings + recherche sémantique."""
import hashlib
import os
import sys
from pathlib import Path

import numpy as np
from sentence_transformers import SentenceTransformer

from load import load_fiches, chunk_fiche

# Modèle conçu pour la recherche (question courte → passage long). Il attend des préfixes.
MODEL_NAME = "intfloat/multilingual-e5-base"
PREFIXE_QUESTION = "query: "
PREFIXE_PASSAGE = "passage: "
# Historique : MiniLM → 5/10 (mini-test) ; MPNet (sans préfixes) → 75 % de recall@3 (jeu de test)

DATA_DIR = Path(__file__).parent.parent / "data"
INDEX_PATH = DATA_DIR / "index.npy"                  # les vecteurs des 7 fiches (v0 à v4)
EMPREINTE_PATH = DATA_DIR / "index_empreinte.txt"    # l'empreinte des textes qui ont servi à les calculer
# v5 : l'index de tout le site, calculé à l'avance sur mon PC et envoyé tout prêt au Space
INDEX_SITE_PATH = DATA_DIR / "index_site.npy"
EMPREINTE_SITE_PATH = DATA_DIR / "index_site_empreinte.txt"

# Sur un Space Hugging Face (la variable SPACE_ID existe), on force le processeur :
# avec ZeroGPU, un modèle placé sur le GPU en dehors d'une fonction @spaces.GPU
# renvoie des vecteurs nuls (bug du 22 déc. : tous les scores à 0.0).
# Sur mon PC, None = choix automatique (la carte graphique si elle est disponible).
if os.getenv("SPACE_ID"):
    DEVICE = "cpu"
else:
    DEVICE = None

# On charge le modèle UNE seule fois, au lancement du fichier
model = SentenceTransformer(MODEL_NAME, device=DEVICE)


def texte_a_encoder(passage: dict) -> str:
    """Le texte réellement encodé pour un passage : préfixe + (titre de la page) + titre de section + texte.

    v5 : pour les passages du site (ils ont une "url"), on ajoute le titre de la PAGE. Sinon, un passage
    « Énergie interne » du chapitre « Premier principe » ne sait pas qu'il parle du premier principe
    (bug du 1er janv.). Les 7 fiches gardent l'ancien format : leurs résultats de la v2 restent comparables.
    """
    if "url" in passage:
        return PREFIXE_PASSAGE + passage["source"] + " › " + passage["section"] + " : " + passage["text"]
    return PREFIXE_PASSAGE + passage["section"] + " : " + passage["text"]


def build_index(chunks: list[dict]):
    """Encode chaque passage en un vecteur. Renvoie une matrice (nb_passages x dimension du modèle)."""
    textes = []
    for passage in chunks:
        textes.append(texte_a_encoder(passage))
    embeddings = model.encode(textes, normalize_embeddings=True, show_progress_bar=True)
    return embeddings


def calculer_empreinte(chunks: list[dict]) -> str:
    """Empreinte SHA-256 du nom du modèle + de tous les textes encodés."""
    h = hashlib.sha256()
    h.update(MODEL_NAME.encode("utf-8"))
    for passage in chunks:
        h.update(texte_a_encoder(passage).encode("utf-8"))
    return h.hexdigest()


def load_or_build_index(chunks: list[dict], index_path: Path = INDEX_PATH,
                        empreinte_path: Path = EMPREINTE_PATH):
    """Recharge l'index si l'empreinte n'a pas changé, sinon le reconstruit et le sauvegarde."""
    empreinte = calculer_empreinte(chunks)

    if index_path.exists() and empreinte_path.exists():
        ancienne = empreinte_path.read_text(encoding="utf-8")
        if empreinte == ancienne:
            print("Index chargé depuis le disque")
            return np.load(index_path)
        print("Index périmé (fiches ou modèle modifiés) : on le reconstruit")

    # float16 : deux fois moins lourd que float32, les scores ne bougent qu'à la 3e décimale
    embeddings = build_index(chunks).astype(np.float16)
    np.save(index_path, embeddings)
    empreinte_path.write_text(empreinte, encoding="utf-8")
    print("Index construit et sauvegardé")
    return embeddings


def search(question: str, chunks: list[dict], embeddings, top_k: int = 3,
           une_par_section: bool = True) -> list[tuple[float, dict]]:
    """Renvoie les top_k passages les plus proches de la question : [(score, passage), ...].

    Si une_par_section est vrai, une section ne peut occuper qu'une seule place dans le résultat.
    """
    q = model.encode(PREFIXE_QUESTION + question, normalize_embeddings=True)
    scores = embeddings @ q

    ordre = np.argsort(scores)[::-1]           # TOUS les passages, du meilleur au moins bon
    resultats = []
    sections_vues = set()                       # les (fiche, section) qui ont déjà une place

    for i in ordre:
        passage = chunks[i]
        cle = (passage["source"], passage["section"])
        if une_par_section and cle in sections_vues:     # section déjà prise → on saute ce passage
            continue
        sections_vues.add(cle)                           # on retient cette section
        resultats.append((float(scores[i]), passage))
        if len(resultats) == top_k:                      # on a assez de passages : on s'arrête
            break
    return resultats


def elargir(resultats: list[tuple[float, dict]], chunks: list[dict],
            max_chars: int = 2500) -> list[tuple[float, dict]]:
    """v5 : on cherche PRÉCIS (un morceau), mais on donne au LLM le CONTEXTE (la section).

    Pour chaque passage trouvé, renvoie un passage « élargi » : les morceaux voisins de la même section,
    autour du morceau trouvé, dans la limite de max_chars caractères (bug du 24 déc. : le tableau
    des 7 couches OSI était dans un morceau voisin, écarté par « une place par section »).
    """
    elargis = []
    for score, passage in resultats:
        # Tous les morceaux de la même section de la même page, dans l'ordre du document
        section = [c for c in chunks
                   if c["source"] == passage["source"] and c["section"] == passage["section"]
                   and c.get("url") == passage.get("url")]
        pos = section.index(passage)                # la position du morceau trouvé dans sa section
        debut, fin = pos, pos + 1                   # on garde section[debut:fin], au départ le morceau seul
        taille = len(passage["text"])

        # On ajoute alternativement le voisin d'avant et celui d'après, tant que ça tient
        while True:
            ajoute = False
            if debut > 0 and taille + len(section[debut - 1]["text"]) <= max_chars:
                debut -= 1
                taille += len(section[debut]["text"])
                ajoute = True
            if fin < len(section) and taille + len(section[fin]["text"]) <= max_chars:
                taille += len(section[fin]["text"])
                fin += 1
                ajoute = True
            if not ajoute:                          # plus aucun voisin ne tient : on s'arrête
                break

        texte = "\n\n".join(c["text"] for c in section[debut:fin])
        elargis.append((score, {**passage, "text": texte}))     # une COPIE du passage, avec le texte élargi
    return elargis


if __name__ == "__main__":
    question = " ".join(sys.argv[1:]) or "Qu'est-ce qu'une bascule JK ?"

    chunks = []
    for fiche in load_fiches():
        chunks.extend(chunk_fiche(fiche))
    embeddings = load_or_build_index(chunks)

    print("\nQuestion :", question, "\n")
    for score, passage in search(question, chunks, embeddings):
        print(f"[{score:.2f}] {passage['source']} › {passage['section']}")
        print(passage["text"][:200], "...\n")
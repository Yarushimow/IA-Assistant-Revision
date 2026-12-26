"""v5 : évaluation de la recherche sur TOUT le site (2 447 passages au lieu de 260).

Deux jeux de test, deux niveaux d'exigence :
  1. les 40 questions de la v2 (data/questions_test.json) : le top k contient-il un passage de la BONNE MATIÈRE ?
     (repère grossier mais automatique : ces questions ont été écrites pour les 7 fiches, pas pour les pages du site)
  2. mes nouvelles questions (data/questions_site.json) : le top k contient-il un passage d'une BONNE PAGE ?
     (repère précis : pour chaque question, j'ai noté à l'avance les pages du site où se trouve la réponse)
"""
import json
from pathlib import Path

from load import load_passages_site
from search import load_or_build_index, search, INDEX_SITE_PATH, EMPREINTE_SITE_PATH

DATA = Path(__file__).parent.parent / "data"

# Code de la fiche (jeu de la v2) → dossier de la matière sur le site
MATIERES = {
    "TE302": "systemes-numeriques",
    "TI301": "sdd-prog2",
    "TI307": "linux",
    "SM301": "probabilites",
    "SM302": "fonctions-plusieurs-variables",
    "SP301": "champs-em",
    "SP303": "physique-moderne",
}

# Les réglages à comparer : (nom affiché, nombre de passages k, une place par section ?)
REGLAGES = [
    ("top 3, une place par section (v2)", 3, True),
    ("top 3, brut", 3, False),
    ("top 5, une place par section", 5, True),
    ("top 5, brut", 5, False),
]


def bonne_matiere(passage: dict, q: dict) -> bool:
    """Jeu de la v2 : le passage vient-il du dossier de la bonne matière ?"""
    return passage["matiere"] == MATIERES[q["fiche"]]


def bonne_page(passage: dict, q: dict) -> bool:
    """Mes nouvelles questions : le passage vient-il d'une des pages attendues ?"""
    for page in q["pages"]:
        if page in passage["url"]:
            return True
    return False


def recall(questions: list[dict], chunks, embeddings, est_pertinent, k: int, une_par_section: bool):
    """Compte les questions pour lesquelles AU MOINS un des k passages trouvés est pertinent."""
    reussites = 0
    echecs = []
    for q in questions:
        resultats = search(q["question"], chunks, embeddings, top_k=k, une_par_section=une_par_section)
        if any(est_pertinent(passage, q) for score, passage in resultats):
            reussites += 1
        else:
            echecs.append((q, resultats))
    return reussites, echecs


def comparer(nom_jeu: str, questions: list[dict], chunks, embeddings, est_pertinent):
    """Affiche le recall de chaque réglage sur un jeu de test, puis les échecs du premier réglage (celui de la v2)."""
    print(f"\n=== {nom_jeu} ({len(questions)} questions) ===")
    echecs_v2 = None
    for nom, k, une_par_section in REGLAGES:
        reussites, echecs = recall(questions, chunks, embeddings, est_pertinent, k, une_par_section)
        print(f"  {nom:36} {reussites:2}/{len(questions)} = {100 * reussites / len(questions):3.0f} %")
        if echecs_v2 is None:
            echecs_v2 = echecs

    print(f"\n  Échecs avec le réglage de la v2 ({len(echecs_v2)}) :")
    for q, resultats in echecs_v2:
        print(f"  ❌ {q['question']}")
        for score, passage in resultats:
            print(f"       [{score:.2f}] {passage['matiere']} › {passage['source']} › {passage['section']}")


if __name__ == "__main__":
    chunks = load_passages_site()
    embeddings = load_or_build_index(chunks, INDEX_SITE_PATH, EMPREINTE_SITE_PATH)

    questions_v2 = json.loads((DATA / "questions_test.json").read_text(encoding="utf-8"))
    comparer("Jeu de la v2 : bonne matière ?", questions_v2, chunks, embeddings, bonne_matiere)

    questions_site = json.loads((DATA / "questions_site.json").read_text(encoding="utf-8"))
    comparer("Mes questions sur le site : bonne page ?", questions_site, chunks, embeddings, bonne_page)
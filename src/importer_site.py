"""v5 : importer TOUT le site P2-PLUS (cours, TD, fiches, annales) comme base de connaissances.

Usage : python src/importer_site.py C:\\P2-PLUS\\docs
Produit data/passages_site.json : la liste des passages, chacun avec sa page, sa section et son lien.
"""
import json
import re
import sys
from pathlib import Path

from load import chunk_fiche

SITE = "https://yarushimow.github.io/P2-PLUS/"
SORTIE = Path(__file__).parent.parent / "data" / "passages_site.json"


def page_a_ignorer(chemin: Path, docs: Path) -> bool:
    """Les pages qu'on n'importe pas : la section TP chiffrée (privée), les brouillons (_xxx.md),
    et les sommaires (index.md : « Plan du cours », « Fiches de révision »…), qui citent tous les sujets
    sans en expliquer aucun et prenaient des places dans le top 3 (bug du 1er janv. : « premier principe »)."""
    relatif = chemin.relative_to(docs).as_posix()
    return "/tp/" in relatif or chemin.name.startswith("_") or chemin.name == "index.md"


def adresse(chemin: Path, docs: Path) -> str:
    """Le lien de la page sur le site : maths/probabilites/cours/chapitre-1.md → .../maths/probabilites/cours/chapitre-1/"""
    relatif = chemin.relative_to(docs).with_suffix("").as_posix()
    if relatif == "index":
        return SITE
    if relatif.endswith("/index"):
        relatif = relatif[: -len("/index")]
    return SITE + relatif + "/"


def nettoyer(texte: str) -> tuple[str, str]:
    """Enlève ce qui sert à MkDocs mais pas au sens. Renvoie (titre de la page, texte propre)."""
    titre = ""
    entete = re.match(r"\A---\n(.*?)\n---\n", texte, flags=re.S)       # l'en-tête YAML (title, icon…)
    if entete:
        cherche = re.search(r"^title:\s*(.+)$", entete.group(1), flags=re.M)
        if cherche:
            titre = cherche.group(1).strip().strip("\"'")
        texte = texte[entete.end():]

    lignes = []
    dans_code = False
    sauter_sous = None            # indentation de l'onglet « Version papier » qu'on est en train de sauter
    for ligne in texte.splitlines():
        retrait = len(ligne) - len(ligne.lstrip())
        contenu = ligne.strip()

        # Onglet « Version papier » : uniquement des photos de diapos → on saute tout son contenu
        if sauter_sous is not None:
            if not contenu or retrait > sauter_sous:
                continue
            sauter_sous = None
        if not dans_code and re.match(r'^===\+?\s+"Version papier"', contenu):
            sauter_sous = retrait
            continue

        if contenu.startswith("```"):
            dans_code = not dans_code
        if dans_code or contenu.startswith("```"):
            lignes.append(contenu if contenu.startswith("```") else ligne[min(retrait, 4 * (retrait // 4)):])
            continue

        # Encadré « !!! definition "Loi de Coulomb" » ou onglet « === "Version simplifiée" » → leur titre seul
        conteneur = re.match(r'^(!!!|\?\?\?\+?|===\+?)\s*\w*\s*(?:"(.*)")?', contenu)
        if conteneur and contenu[:3] in ("!!!", "?" * 3, "==="):   # "?" * 3 = les encadrés repliables
            if conteneur.group(2):
                lignes.append(conteneur.group(2) + " :")
            continue
        if contenu.startswith("--8<--"):              # inclusion de fichier (schémas SVG)
            continue
        lignes.append(contenu)                         # le décalage des encadrés/onglets ne porte pas de sens
    texte = "\n".join(lignes)

    texte = re.sub(r"\[!\[[^\]]*\]\([^)]*\)(\{[^}]*\})?\]\([^)]*\)", "", texte)   # image cliquable
    texte = re.sub(r"!\[[^\]]*\]\([^)]*\)(\{[^}]*\})?", "", texte)                    # image
    texte = re.sub(r"<[^>]+>", "", texte)                      # balises HTML (<div class="agenda-…">…)
    texte = re.sub(r":(material|octicons|fontawesome)-[a-z0-9-]+:", "", texte)   # icônes :material-sigma:
    texte = re.sub(r"\{\s*[.:#][^}\n]*\}", "", texte)          # attributs { .md-button } (pas le LaTeX)
    texte = re.sub(r"\n{3,}", "\n\n", texte)                   # lignes vides en trop

    if not titre:                                              # pas de title: → le premier titre # de la page
        cherche = re.search(r"^#\s+(.+)$", texte, flags=re.M)
        titre = cherche.group(1).strip() if cherche else ""
    return titre, texte


def importer(docs: Path) -> list[dict]:
    passages = []
    for chemin in sorted(docs.rglob("*.md")):
        if page_a_ignorer(chemin, docs):
            continue
        titre, texte = nettoyer(chemin.read_text(encoding="utf-8"))
        matiere = chemin.relative_to(docs).parts[1] if len(chemin.relative_to(docs).parts) > 2 else ""
        for passage in chunk_fiche({"source": titre or chemin.stem, "text": texte}):
            passage["url"] = adresse(chemin, docs)
            passage["matiere"] = matiere
            passages.append(passage)
    return passages


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("Usage : python src/importer_site.py C:\\P2-PLUS\\docs")
    docs = Path(sys.argv[1])
    passages = importer(docs)
    SORTIE.write_text(json.dumps(passages, ensure_ascii=False, indent=1), encoding="utf-8")
    pages = {p["url"] for p in passages}
    print(f"{len(pages)} pages, {len(passages)} passages → {SORTIE}")

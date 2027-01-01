"""Étape 3 : RAG = recherche dans les fiches + génération avec un LLM (Ollama en local, ou Gemini en ligne)."""
import os
import sys

import ollama
from dotenv import load_dotenv
from google import genai
from google.genai import errors, types

from load import load_fiches, chunk_fiche, load_passages_site
from search import load_or_build_index, search, elargir, INDEX_SITE_PATH, EMPREINTE_SITE_PATH

load_dotenv()                                  # lit le fichier .env (clé Gemini)

MODELE_OLLAMA = "mistral"                      # local, téléchargé avec « ollama pull mistral »
# En ligne, du préféré au dernier recours, TESTÉS le 8 nov. avec diagnostic_gemini.py
# (3.8 retiré : 503 et 504 à répétition ; 2.5 retiré par Google : 404 pour les nouveaux comptes)
MODELES_GEMINI = ["gemini-3.7-flash", "gemini-3.6-flash", "gemini-3.5-flash", "gemini-3.5-flash-lite"]

# v5 : température basse = réponses stables (même question → même réponse), au lieu de réponses variées
TEMPERATURE = 0.1

# Les règles du jeu : envoyées comme consignes « system », séparées de la demande.
# v5 : l'assistant peut EXPLIQUER avec ses mots (la forme), mais tous les FAITS viennent des extraits (le fond).
CONSIGNES = """Tu es un assistant de révision pour un étudiant ingénieur (EFREI, prépa intégrée).
Réponds à sa question à partir des extraits de SES cours fournis.
- Explique avec tes propres mots, de façon pédagogique : l'idée principale d'abord, puis les détails utiles (formule, conditions d'application, exemple) s'ils figurent dans les extraits.
- Tous les faits (définitions, formules, valeurs, commandes, méthodes) doivent venir des extraits. N'ajoute aucune formule ni aucun fait qui n'y figure pas.
- Écris les formules en LaTeX, entre $...$ dans le texte ou $$...$$ sur une ligne à part, comme dans les extraits.
- Si les extraits ne permettent pas de répondre, dis exactement : « Je ne trouve pas la réponse dans tes cours. »
- À la fin, indique entre crochets les extraits utilisés, par exemple [Extrait 1].
- Réponds en français, de façon claire et concise (une dizaine de lignes, sauf si un tableau est nécessaire)."""


class GeminiIndisponible(Exception):
    """Notre propre erreur : aucun modèle Gemini n'a pu répondre."""
    pass


def construire_prompt(question: str, resultats: list[tuple[float, dict]]) -> str:
    """Assemble les extraits trouvés et la question (les consignes sont à part, dans CONSIGNES)."""
    extraits = ""
    numero = 1
    for score, passage in resultats:
        extraits += f"[Extrait {numero} — {passage['source']} › {passage['section']}]\n"
        extraits += passage['text'] + "\n\n"
        numero += 1

    prompt = f"""EXTRAITS :
{extraits}

QUESTION : {question}
"""
    return prompt


def generer_gemini(consignes: str, prompt: str) -> str:
    """Essaie chaque modèle Gemini dans l'ordre ; passe au suivant s'il est surchargé, retiré ou à court de quota."""
    client = genai.Client(
        api_key=os.getenv("GEMINI_API_KEY"),
        http_options=types.HttpOptions(
            timeout=30_000,                                       # 30 s maximum par appel : jamais d'attente infinie
            retry_options=types.HttpRetryOptions(attempts=2),     # 2 essais par modèle, puis on passe au suivant
        ),
    )
    for modele in MODELES_GEMINI:
        try:
            reponse = client.models.generate_content(
                model=modele,
                contents=prompt,
                config=types.GenerateContentConfig(system_instruction=consignes, temperature=TEMPERATURE),
            )
            return reponse.text                                   # ça a marché : on sort tout de suite
        except errors.APIError as e:
            # 404 = modèle retiré, 429 = quota atteint, 5xx = surcharge : un autre modèle peut marcher
            if e.code in (404, 429) or e.code >= 500:
                print(f"  ({modele} : erreur {e.code}, on essaie le modèle suivant)")
            else:
                raise                                             # ex. clé invalide : inutile de changer de modèle
        except Exception as e:
            # Autres problèmes réseau, par exemple la limite de 30 s dépassée
            print(f"  ({modele} : {type(e).__name__}, on essaie le modèle suivant)")
    raise GeminiIndisponible("Aucun modèle Gemini n'a pu répondre")   # tous ont échoué


def generer(consignes: str, prompt: str, fournisseur: str) -> str:
    """Envoie les consignes et le prompt au LLM choisi, et renvoie sa réponse (texte)."""
    if fournisseur == "ollama":
        reponse = ollama.chat(
            model=MODELE_OLLAMA,
            messages=[
                {"role": "system", "content": consignes},
                {"role": "user", "content": prompt},
            ],
            options={"temperature": TEMPERATURE},
        )
        return reponse.message.content

    elif fournisseur == "gemini":
        return generer_gemini(consignes, prompt)

    else:
        raise ValueError(f"Fournisseur inconnu : {fournisseur}")


def repondre(question: str, chunks: list[dict], embeddings, fournisseur: str = "ollama") -> tuple[str, list]:
    """Pipeline RAG complet : chercher les passages, les élargir à leur section, faire répondre le LLM."""
    resultats = search(question, chunks, embeddings)          # R : Retrieval (des morceaux précis)
    contexte = elargir(resultats, chunks)                          # v5 : chaque morceau → sa section autour
    prompt = construire_prompt(question, contexte)             # A : Augmentation (avec le contexte élargi)
    texte = generer(CONSIGNES, prompt, fournisseur)            # G : Generation
    return texte, resultats                                    # les sources restent les morceaux trouvés


if __name__ == "__main__":
    # On lit les arguments : « --gemini » choisit le modèle, « --site » la base, le reste forme la question
    arguments = sys.argv[1:]
    fournisseur = "ollama"
    if "--gemini" in arguments:
        fournisseur = "gemini"
        arguments.remove("--gemini")
    base = "fiches"
    if "--site" in arguments:
        base = "site"
        arguments.remove("--site")
    question = " ".join(arguments) or "Qu'est-ce qu'une bascule JK ?"

    if base == "site":
        # v5 : tout le site P2-PLUS (passages et index déjà prêts dans data/)
        chunks = load_passages_site()
        embeddings = load_or_build_index(chunks, INDEX_SITE_PATH, EMPREINTE_SITE_PATH)
    else:
        # v0 à v4 : les 7 fiches
        chunks = []
        for fiche in load_fiches():
            chunks.extend(chunk_fiche(fiche))
        embeddings = load_or_build_index(chunks)

    texte, resultats = repondre(question, chunks, embeddings, fournisseur)

    print(f"\nRÉPONSE ({fournisseur}, base : {base}) :\n")
    print(texte)
    print("\nSOURCES :")
    for score, passage in resultats:
        print(f"  [{score:.2f}] {passage['source']} › {passage['section']}  {passage.get('url', '')}")
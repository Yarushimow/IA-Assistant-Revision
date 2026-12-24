"""v5 : interface Gradio de l'assistant (démo en ligne sur Hugging Face Spaces, ZeroGPU), sur tout le site P2-PLUS."""
# ZeroGPU : le module `spaces` doit être importé AVANT torch (donc avant search.py),
# et le Space doit contenir au moins une fonction @spaces.GPU, sinon il refuse de démarrer.
# En local, ce module n'est pas installé : on s'en passe.
try:
    import spaces
    SUR_HUGGING_FACE = True
except ImportError:
    SUR_HUGGING_FACE = False

import gradio as gr

from load import load_passages_site
from search import load_or_build_index, INDEX_SITE_PATH, EMPREINTE_SITE_PATH
from rag import repondre, GeminiIndisponible

# ---------- Chargé UNE seule fois, au démarrage ----------
# v5 : tout le site (336 pages) ; l'index est déjà calculé (data/index_site.npy) : chargé en 1 s
chunks = load_passages_site()
embeddings = load_or_build_index(chunks, INDEX_SITE_PATH, EMPREINTE_SITE_PATH)

# Formules : $...$ dans le texte, $$...$$ sur une ligne à part (comme sur le site)
LATEX = [
    {"left": "$$", "right": "$$", "display": True},
    {"left": "$", "right": "$", "display": False},
]


if SUR_HUGGING_FACE:
    @spaces.GPU(duration=10)
    def sonde_gpu():
        """Jamais appelée : sert seulement à passer la vérification de démarrage de ZeroGPU.
        La recherche (e5) tourne sur le processeur, ce qui suffit pour une question à la fois,
        et le quota de GPU gratuit reste intact."""
        return "ok"


def question(q):
    """Pose une question à l'assistant. Renvoie (réponse, sources), toutes les deux en Markdown."""
    q = q.strip()
    if not q:
        raise gr.Error("Écris une question d'abord.")      # affiche une erreur dans l'interface

    try:
        texte, resultats = repondre(q, chunks, embeddings, "gemini")
    except GeminiIndisponible:
        raise gr.Error("L'assistant est surchargé, réessaie dans quelques instants.")

    # Rien trouvé : pas de sources (elles n'auraient aucun rapport avec la question)
    if texte.startswith("Je ne trouve pas"):
        return texte, ""

    # Chaque source est un lien Markdown [texte](adresse) vers la page du cours
    lignes = ["**Sources :**"]
    for score, passage in resultats:
        lignes.append(f"- [{passage['source']} › {passage['section']}]({passage['url']})")
    return texte, "\n".join(lignes)


# ---------- L'interface ----------
with gr.Blocks(title="Assistant de révision IA") as demo:
    gr.Markdown(
        "# 🧠 Pose ta question à mes cours\n"
        "Assistant RAG sur **tout mon site de révision** EFREI P2-PLUS (336 pages : cours, TD, fiches, annales) : "
        "recherche sémantique (e5 multilingue), puis explication par Gemini, **uniquement** à partir des passages "
        "trouvés. S'il ne trouve rien, il le dit. Chaque source renvoie à la page du cours."
    )
    champ = gr.Textbox(label="Ta question", placeholder="Ex : C'est quoi le théorème d'Ampère ?")
    bouton = gr.Button("Demander", variant="primary")
    reponse = gr.Markdown(latex_delimiters=LATEX)
    sources = gr.Markdown()

    gr.Examples(
        [
            "C'est quoi le théorème d'Ampère ?",
            "Qu'est-ce qu'une bascule JK ?",
            "Comment supprimer un élément d'une liste chaînée ?",
            "Quelle est la capitale de l'Australie ?",
        ],
        inputs=champ,
    )

    # Le bouton appelle question() ; api_name en fait aussi une route d'API, /question
    bouton.click(question, inputs=champ, outputs=[reponse, sources], api_name="question")
    # Appuyer sur Entrée dans la case = même chose
    champ.submit(question, inputs=champ, outputs=[reponse, sources])

if __name__ == "__main__":
    demo.launch()
"""v4 : interface Gradio de l'assistant (démo en ligne sur Hugging Face Spaces, ZeroGPU)."""
# ZeroGPU : le module `spaces` doit être importé AVANT torch (donc avant search.py),
# et le Space doit contenir au moins une fonction @spaces.GPU, sinon il refuse de démarrer.
# En local, ce module n'est pas installé : on s'en passe.
try:
    import spaces
    SUR_HUGGING_FACE = True
except ImportError:
    SUR_HUGGING_FACE = False

import gradio as gr

from load import load_fiches, chunk_fiche
from search import load_or_build_index
from rag import repondre, GeminiIndisponible

# ---------- Chargé UNE seule fois, au démarrage ----------
chunks = []
for fiche in load_fiches():
    chunks.extend(chunk_fiche(fiche))
embeddings = load_or_build_index(chunks)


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

    # DIAGNOSTIC (temporaire) : ce que la recherche a trouvé, visible dans les logs du Space
    print("RECHERCHE :", [(round(float(score), 2), p["section"]) for score, p in resultats], flush=True)

    # Rien trouvé : pas de sources (elles n'auraient aucun rapport avec la question)
    if texte.startswith("Je ne trouve pas"):
        return texte, ""

    lignes = ["**Sources :**"]
    for score, passage in resultats:
        lignes.append(f"- {passage['source']} › {passage['section']} ({score:.2f})")
    return texte, "\n".join(lignes)


# ---------- L'interface ----------
with gr.Blocks(title="Assistant de révision IA") as demo:
    gr.Markdown(
        "# 🧠 Pose ta question à mes fiches\n"
        "Assistant RAG sur mes fiches de révision EFREI (P2-PLUS) : recherche sémantique "
        "(e5 multilingue) puis rédaction par Gemini, **uniquement** à partir des passages trouvés. "
        "S'il ne trouve rien, il le dit."
    )
    champ = gr.Textbox(label="Ta question", placeholder="Ex : Qu'est-ce qu'une bascule JK ?")
    bouton = gr.Button("Demander", variant="primary")
    reponse = gr.Markdown()
    sources = gr.Markdown()

    gr.Examples(
        ["Qu'est-ce qu'une bascule JK ?", "Quelles sont les 7 couches du modèle OSI ?"],
        inputs=champ,
    )

    # Le bouton appelle question() ; api_name en fait aussi une route d'API, /question
    bouton.click(question, inputs=champ, outputs=[reponse, sources], api_name="question")
    # Appuyer sur Entrée dans la case = même chose
    champ.submit(question, inputs=champ, outputs=[reponse, sources])

if __name__ == "__main__":
    demo.launch()
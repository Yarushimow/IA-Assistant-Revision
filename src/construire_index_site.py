"""v5 : calculer l'index de TOUT le site, une fois, sur mon PC (carte graphique), pour l'envoyer tout prêt au Space.

À relancer après chaque `python src/importer_site.py C:\\P2-PLUS\\docs` (quand le site a changé).
"""
import time

from load import load_passages_site
from search import load_or_build_index, INDEX_SITE_PATH, EMPREINTE_SITE_PATH

debut = time.perf_counter()
passages = load_passages_site()
embeddings = load_or_build_index(passages, INDEX_SITE_PATH, EMPREINTE_SITE_PATH)
duree = time.perf_counter() - debut

print(f"{len(passages)} passages → matrice de forme {embeddings.shape}, type {embeddings.dtype}")
print(f"Taille en mémoire : {embeddings.nbytes / 1e6:.1f} Mo ; calculé en {duree:.0f} s")
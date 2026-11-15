"""Build the vector store and test a search with both retrievers.

    python -m factcheck.build_index "a claim to search for"

The first run downloads the embedding model (~470 MB) - after that it works offline.
"""
import sys

from .retrieval import get_store

# =============================================================
# the entry point for the script
# =============================================================
def main():
    query = " ".join(sys.argv[1:]) or "salt water cures the virus"
    print(f'Query: "{query}"\n')
    for kind in ("tfidf", "neural"):
        store = get_store(kind)
        print(f"[{store.name}] {len(store.items)} fact-checks · match threshold {store.threshold}")
        for fc, score in store.search(query, k=3):
            mark = "MATCH" if score >= store.threshold else "     "
            print(f"   {mark} {score:.3f}  [{fc.id}] {fc.verdict:12s} {fc.claim_en}")
        print()


if __name__ == "__main__":
    main()
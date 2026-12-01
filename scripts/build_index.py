"""Embed manual chunks (arctic-embed-s) and equipment images (SigLIP) into Qdrant."""
from retrieval import INDEX_PATH, build_index

client = build_index()
for name in ("knowledge_chunks", "equipment_images"):
    print(f"{name}: {client.count(name).count} points")
print(f"index stored at {INDEX_PATH}")
client.close()

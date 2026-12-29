"""Ingest markdown policy docs from data/policies/ into PostgreSQL pgvector.

Safe to re-run anytime a policy is added, edited, or deleted:
clears old chunks and re-indexes every .md file cleanly.
"""

import re
import sys
from pathlib import Path

from sentence_transformers import SentenceTransformer
from sqlalchemy import delete, func, select

ROOT_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT_DIR))

from app.core.database import SessionLocal
from app.models import PolicyChunk

POLICIES_DIR = ROOT_DIR / "data" / "policies"
EMBED_MODEL_NAME = "all-MiniLM-L6-v2"  # 384-dim vectors (matches Vector(384))


def split_markdown_by_section(text: str, source_file: str) -> list[dict[str, str]]:
    """Split a policy markdown file on '## ' headings so rules stay intact."""
    lines = text.strip().splitlines()
    doc_title = source_file
    for line in lines:
        if line.startswith("# "):
            doc_title = line.removeprefix("# ").strip()
            break

    # Split cleanly at every level-2 heading ("## ...")
    sections = re.split(r"(?=^## )", text.strip(), flags=re.MULTILINE)

    chunks: list[dict[str, str]] = []
    for section in sections:
        cleaned = section.strip()
        if not cleaned or len(cleaned) < 40:
            continue

        first_line = cleaned.splitlines()[0]
        if first_line.startswith("## "):
            section_title = f"{doc_title} — {first_line.removeprefix('## ').strip()}"
            content = f"Document: {doc_title}\nSource: {source_file}\n\n{cleaned}"
        else:
            section_title = f"{doc_title} — Overview"
            content = f"Source: {source_file}\n\n{cleaned}"

        chunks.append({"title": section_title, "content": content})

    return chunks


def main() -> None:
    files = sorted(POLICIES_DIR.glob("*.md"))
    if not files:
        raise FileNotFoundError(f"No .md policy files found in {POLICIES_DIR}")

    print(f"Found {len(files)} policy files. Splitting into section chunks ...")
    all_chunks: list[dict] = []
    for file_path in files:
        text = file_path.read_text(encoding="utf-8")
        sections = split_markdown_by_section(text, file_path.name)
        for idx, sec in enumerate(sections):
            all_chunks.append(
                {
                    "source_file": file_path.name,
                    "chunk_index": idx,
                    "title": sec["title"],
                    "content": sec["content"],
                }
            )

    print(f"Total chunks created: {len(all_chunks)}")
    print(f"Loading embedding model '{EMBED_MODEL_NAME}' ...")
    model = SentenceTransformer(EMBED_MODEL_NAME)

    texts = [c["content"] for c in all_chunks]
    # normalize_embeddings=True makes cosine distance search exact and fast!
    embeddings = model.encode(texts, normalize_embeddings=True, show_progress_bar=False)

    with SessionLocal() as db:
        # Clear previous chunks so edited/deleted policy files stay perfectly in sync
        db.execute(delete(PolicyChunk))

        for chunk, emb in zip(all_chunks, embeddings):
            db.add(
                PolicyChunk(
                    source_file=chunk["source_file"],
                    chunk_index=chunk["chunk_index"],
                    title=chunk["title"],
                    content=chunk["content"],
                    embedding=emb.tolist(),
                )
            )
        db.commit()

        total_saved = db.scalar(select(func.count(PolicyChunk.id)))
        print(f"Done! Stored {total_saved} policy chunks with 384-dim vectors in PostgreSQL.")


if __name__ == "__main__":
    main()
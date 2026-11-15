"""Reading attachments: photos/screenshots (vision model) and documents (text extraction).

    validate(text, files)        -> list of problems to show the user (empty = OK)
    save_upload(name, bytes)     -> saves to data/uploads/, returns info dict
    read_all(attachments)        -> (combined text, per-file results)

Limitation (worth mentioning in the report): the bot can READ and DESCRIBE a photo,
but cannot tell where or when it was really taken. That needs a reverse image search
(e.g. Google Lens, TinEye) - a job for human reviewers.
"""
import base64
import io
import mimetypes
import uuid
from pathlib import Path

from pydantic import BaseModel, Field

from . import config, prompts

IMAGE_TYPES = ["jpg", "jpeg", "png", "webp", "gif"]
DOC_TYPES = ["pdf", "docx", "txt", "md"]
ALLOWED_TYPES = IMAGE_TYPES + DOC_TYPES

MAX_FILES = 5             # per message
MAX_FILE_MB = 10          # per file
MAX_TEXT_CHARS = 4000     # typed text per message
MAX_DOC_CHARS = 6000      # text kept from one document (claims are usually short)
MAX_IMAGE_SIDE = 1600     # big phone photos are shrunk before sending (faster, cheaper)


# ==============================================================
# validation (error handling)
# ==============================================================
def validate(text: str, files) -> list[str]:
    """Check a message before doing anything expensive.
    `files` are objects with .name and .size (e.g. Streamlit uploads)."""
    problems = []
    if len(text) > MAX_TEXT_CHARS:
        problems.append(f"Your message is too long ({len(text)} characters). Please send at most {MAX_TEXT_CHARS}.")
    if len(files) > MAX_FILES:
        problems.append(f"Please attach at most {MAX_FILES} files at a time.")
    for f in files:
        ext = Path(f.name).suffix.lower().lstrip(".")
        if ext not in ALLOWED_TYPES:
            problems.append(f"'{f.name}' is not a supported file type ({', '.join(ALLOWED_TYPES)}).")
        if f.size > MAX_FILE_MB * 1024 * 1024:
            problems.append(f"'{f.name}' is larger than {MAX_FILE_MB} MB.")
    return problems


# ==============================================================
# saving the uploaded files (to data/uploads/) with random names (avoids clashes and odd characters)
# ==============================================================
def save_upload(name: str, data: bytes) -> dict:
    """Save a file with a random name (avoids clashes and odd characters)."""
    config.UPLOADS_DIR.mkdir(parents=True, exist_ok=True)
    ext = Path(name).suffix.lower().lstrip(".")
    path = config.UPLOADS_DIR / f"{uuid.uuid4().hex[:12]}.{ext}"
    path.write_bytes(data)
    return {"name": name, "path": str(path),
            "mime": mimetypes.guess_type(name)[0] or "application/octet-stream",
            "kind": "image" if ext in IMAGE_TYPES else "document"}


# ==============================================================
# scanning images (vision model) and reading documents (text extraction)
# =============================================================
class ImageReading(BaseModel):
    text_in_image: str = Field(description="ALL text visible in the image, copied exactly in its original "
                                           "language and script. Empty if there is no text.")
    description: str = Field(description="Short, neutral English description of what the image shows "
                                         "(people, place, event, visible signs of editing). No names of people.")
    image_type: str = Field(description="e.g. 'social media screenshot', 'news screenshot', 'photo', 'meme', 'document'")

# the vision model can read text in many languages, but the description is always in English.
def _image_data_url(path: str, mime: str) -> str:
    """Images are sent to the model inside the request as base64 text ('data URL')."""
    data = Path(path).read_bytes()
    try:
        from PIL import Image

        img = Image.open(io.BytesIO(data))
        if max(img.size) > MAX_IMAGE_SIDE:
            img.thumbnail((MAX_IMAGE_SIDE, MAX_IMAGE_SIDE))
            buf = io.BytesIO()
            img.convert("RGB").save(buf, format="JPEG", quality=88)
            data, mime = buf.getvalue(), "image/jpeg"
    except Exception:
        pass   # if resizing fails, send the original
    return f"data:{mime};base64,{base64.b64encode(data).decode()}"


def read_image(path: str, mime: str) -> ImageReading:
    from langchain_core.messages import HumanMessage, SystemMessage

    from .llm import get_structured_llm

    return get_structured_llm(ImageReading, task="vision").invoke([
        SystemMessage(prompts.READ_IMAGE),
        HumanMessage(content=[    # a message with text AND an image
            {"type": "text", "text": "Read and describe this image."},
            {"type": "image_url", "image_url": {"url": _image_data_url(path, mime)}},
        ]),
    ])


# ==============================================================
# reading documents (text extraction)
# =============================================================
def read_document(path: str) -> str:
    ext = Path(path).suffix.lower()
    if ext == ".pdf":
        from pypdf import PdfReader
        text = "\n".join((page.extract_text() or "") for page in PdfReader(path).pages)
    elif ext == ".docx":
        from docx import Document
        text = "\n".join(p.text for p in Document(path).paragraphs)
    else:
        text = Path(path).read_text(encoding="utf-8", errors="replace")
    text = text.strip()
    if len(text) > MAX_DOC_CHARS:
        text = text[:MAX_DOC_CHARS] + "\n[... document cut off ...]"
    return text


# ==============================================================
# everything together
# =============================================================
def read_all(attachments: list[dict]) -> tuple[str, list[dict]]:
    """Read every attachment. One unreadable file never stops the others (error handling)."""
    parts, results = [], []
    for i, a in enumerate(attachments, 1):
        try:
            if a["kind"] == "image":
                r = read_image(a["path"], a["mime"])
                block = f"[Attachment {i}: {r.image_type}]"
                if r.text_in_image.strip():
                    block += f"\nText in the image:\n{r.text_in_image.strip()}"
                block += f"\nImage description (English): {r.description}"
                results.append({**a, "text": r.text_in_image, "description": r.description, "type": r.image_type})
            else:
                text = read_document(a["path"])
                block = f"[Attachment {i}: document '{a['name']}']\n{text or '(no readable text)'}"
                results.append({**a, "text": text})
        except Exception as e:
            from .logs import get_logger
            get_logger("attachments").exception("Could not read %s", a.get("name"))
            block = f"[Attachment {i}: '{a.get('name')}' could not be read]"
            results.append({**a, "error": f"{type(e).__name__}: {e}"})
        parts.append(block)
    return "\n\n".join(parts), results


# ==============================================================
# quick test
# ==============================================================
if __name__ == "__main__":
    import sys

    paths = sys.argv[1:]
    if not paths:
        sys.exit("Usage: python -m factcheck.attachments <image or document> [more files]")

    attachments = [save_upload(Path(p).name, Path(p).read_bytes()) for p in paths]
    combined, results = read_all(attachments)
    for r in results:
        print(f"--- {r['name']} ({r['kind']})")
        if r.get("error"):
            print("  ERROR:", r["error"])
        elif r["kind"] == "image":
            print("  type       :", r["type"])
            print("  description:", r["description"])
            print("  text       :", (r["text"] or "-")[:500])
        else:
            print(f"  {len(r['text'])} characters:", r["text"][:300])
    print("\n=== Combined text that goes to translation ===\n" + combined)
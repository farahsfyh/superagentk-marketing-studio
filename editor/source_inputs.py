"""Bounded source extraction. Remote URLs cannot reach private/local services."""

import csv, html, http.client, io, ipaddress, json, re, socket, ssl
from itertools import islice
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlsplit, urljoin
from .plan import require

MAX_BYTES = 12 * 1024 * 1024


def fetch_public(url, redirects=4):
    require(
        isinstance(url, str) and len(url) <= 2048, "Use a valid public website link."
    )
    parts = urlsplit(url)
    require(
        parts.scheme in ("http", "https")
        and parts.hostname
        and not parts.username
        and not parts.password
        and parts.port in (None, 80, 443),
        "Use a public HTTP or HTTPS link.",
    )
    addresses = socket.getaddrinfo(
        parts.hostname,
        parts.port or (443 if parts.scheme == "https" else 80),
        type=socket.SOCK_STREAM,
    )
    require(
        addresses and all(ipaddress.ip_address(a[4][0]).is_global for a in addresses),
        "Private and local source links are blocked.",
    )
    # Pin the validated address rather than resolving again when connecting.
    conn = http.client.HTTPConnection(
        addresses[0][4][0],
        parts.port or (443 if parts.scheme == "https" else 80),
        timeout=25,
    )
    try:
        conn.connect()
        if parts.scheme == "https":
            conn.sock = ssl.create_default_context().wrap_socket(
                conn.sock, server_hostname=parts.hostname
            )
        conn.request(
            "GET",
            (parts.path or "/") + (("?" + parts.query) if parts.query else ""),
            headers={
                "Host": parts.netloc,
                "User-Agent": "BrandVideoStudio/1.0",
                "Accept": "text/html,application/pdf,image/*",
            },
        )
        response = conn.getresponse()
        if response.status in (301, 302, 303, 307, 308):
            require(redirects > 0, "Too many source redirects.")
            return fetch_public(
                urljoin(url, response.getheader("Location", "")), redirects - 1
            )
        require(response.status == 200, "The source website could not be read.")
        body = response.read(MAX_BYTES + 1)
        require(len(body) <= MAX_BYTES, "Source exceeds 12 MB.")
        return body, response.getheader("Content-Type", ""), url
    finally:
        conn.close()


class Page(HTMLParser):
    def __init__(self, base):
        super().__init__()
        self.base = base
        self.text = []
        self.images = []
        self.skip = 0

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag in ("script", "style", "noscript"):
            self.skip += 1
        if tag == "img" and attrs.get("src") and attrs.get("alt"):
            self.images.append(
                {"name": attrs["alt"], "url": urljoin(self.base, attrs["src"])}
            )

    def handle_endtag(self, tag):
        if tag in ("script", "style", "noscript"):
            self.skip = max(0, self.skip - 1)

    def handle_data(self, data):
        if not self.skip and data.strip():
            self.text.append(data.strip())


_ocr = None


def ocr_image(path):
    global _ocr
    try:
        from rapidocr_onnxruntime import RapidOCR

        if _ocr is None:
            _ocr = RapidOCR()
        result, _ = _ocr(str(path))
    except ImportError:
        raise ValueError(
            "Install editor/source-requirements.txt for document and screen OCR."
        ) from None
    rows = []
    for box, text, score in result or []:
        if score >= 0.4:
            xs = [p[0] for p in box]
            ys = [p[1] for p in box]
            rows.append({"text": text, "box": [min(xs), min(ys), max(xs), max(ys)]})
    return rows


def document_text(path):
    suffix = path.suffix.lower()
    if suffix == ".pdf":
        from pypdf import PdfReader

        reader = PdfReader(path)
        require(len(reader.pages) <= 100, "Use a document of up to 100 pages.")
        import tempfile

        pages = []
        raster = None
        try:
            for index, page in enumerate(reader.pages):
                text = page.extract_text() or ""
                if not text.strip():
                    import pypdfium2

                    if raster is None:
                        raster = pypdfium2.PdfDocument(str(path))
                    with tempfile.TemporaryDirectory() as folder:
                        image = Path(folder) / "page.png"
                        bitmap = raster[index].render(scale=1.5)
                        bitmap.to_pil().save(image)
                        bitmap.close()
                        text = "\n".join(row["text"] for row in ocr_image(image))
                require(
                    text.strip(),
                    f"Page {index+1} has no readable text. Upload a clearer scan.",
                )
                pages.append(text)
            return "\n".join(pages)
        finally:
            if raster is not None:
                raster.close()
    if suffix == ".docx":
        from docx import Document

        doc = Document(path)
        return "\n".join(
            [p.text for p in doc.paragraphs]
            + [
                " | ".join(c.text for c in row.cells)
                for t in doc.tables
                for row in t.rows
            ]
        )
    if suffix == ".xlsx":
        from openpyxl import load_workbook

        book = load_workbook(path, read_only=True, data_only=True)
        try:
            return "\n".join(
                " | ".join(str(x) for x in row if x is not None)
                for sheet in book
                for row in islice(sheet.iter_rows(values_only=True), 3000)
            )
        finally:
            book.close()
    if suffix in (".csv", ".txt"):
        return path.read_text(encoding="utf-8-sig")[:150000]
    if suffix in (".jpg", ".jpeg", ".png", ".webp"):
        return "\n".join(row["text"] for row in ocr_image(path))
    raise ValueError("Choose PDF, Word, XLSX, CSV, image or text.")


def extract(demo, text, keys, job_root):
    evidence = []
    images = []
    if text.strip():
        if re.match(r"^https?://\S+$", text.strip()):
            body, kind, url = fetch_public(text.strip())
            if "pdf" in kind:
                target = job_root / "source.pdf"
                target.write_bytes(body)
                value = document_text(target)
            else:
                page = Page(url)
                page.feed(body.decode("utf-8", errors="replace"))
                value = "\n".join(page.text)
                images = page.images[:20]
            evidence.append({"source": url, "text": value[:100000]})
        else:
            evidence.append({"source": "User-provided text", "text": text[:100000]})
    assets = {a["key"]: a for a in demo.state["assets"]}
    for key in keys:
        asset = assets[key]
        if asset["kind"] == "document":
            evidence.append(
                {
                    "source": asset["name"],
                    "text": document_text(demo.store.path(key))[:100000],
                }
            )
    return evidence, images

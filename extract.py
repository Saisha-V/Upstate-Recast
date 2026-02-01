import fitz  # PyMuPDF
import base64
import json
from reportlab.lib.pagesizes import LETTER
from reportlab.pdfgen import canvas
import os
import requests

CLAUDE_API_KEY = os.getenv("CLAUDE_API_KEY")

# -------------------------
# Step 1: Read PDF pages
# -------------------------
def extract_pdf_text_and_images(pdf_path):
    doc = fitz.open(pdf_path)
    pages = []

    for page in doc:
        text = page.get_text()
        pix = page.get_pixmap()
        img_bytes = pix.tobytes("png")
        img_base64 = base64.b64encode(img_bytes).decode("utf-8")

        pages.append({
            "text": text,
            "image": img_base64
        })

    return pages


# -------------------------
# Step 2: Send to Claude
# -------------------------
def call_claude(pages):
    prompt = """
Extract underground pipe and drainage data from this document.
Return ONLY valid JSON with fields:
pipe_id, from_node, to_node, top_elevation, invert_elevation, diameter, length, system_name.
"""

    payload = {
        "model": "claude-3-5-sonnet-20241022",
        "max_tokens": 2048,
        "messages": [
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": prompt},
                    *[
                        {
                            "type": "image",
                            "source": {
                                "type": "base64",
                                "media_type": "image/png",
                                "data": p["image"]
                            }
                        }
                        for p in pages
                    ]
                ]
            }
        ]
    }

    response = requests.post(
        "https://api.anthropic.com/v1/messages",
        headers={
            "x-api-key": CLAUDE_API_KEY,
            "anthropic-version": "2023-06-01",
            "content-type": "application/json"
        },
        json=payload
    )

    result = response.json()
    return json.loads(result["content"][0]["text"])


# -------------------------
# Step 3: Generate Output PDF
# -------------------------
def generate_output_pdf(data, output_path):
    c = canvas.Canvas(output_path, pagesize=LETTER)
    width, height = LETTER

    y = height - 40
    c.setFont("Helvetica", 10)

    c.drawString(40, y, "PIPE DATA SUMMARY")
    y -= 30

    for row in data:
        for key, value in row.items():
            c.drawString(40, y, f"{key}: {value}")
            y -= 15
        y -= 10

        if y < 50:
            c.showPage()
            y = height - 40

    c.save()


# -------------------------
# Main Runner
# -------------------------
if __name__ == "__main__":
    pages = extract_pdf_text_and_images("input.pdf")
    extracted_data = call_claude(pages)
    generate_output_pdf(extracted_data, "output.pdf")
    print(" Output PDF generated")

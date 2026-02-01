"""Debug script - high resolution OCR"""

import fitz
import easyocr
import numpy as np
from PIL import Image
import io
import re

print("Loading OCR...")
reader = easyocr.Reader(['en'], gpu=False, verbose=False)

doc = fitz.open("input.pdf")
page = doc[0]

# Try 4x resolution
mat = fitz.Matrix(4.0, 4.0)
pix = page.get_pixmap(matrix=mat)
img_bytes = pix.tobytes("png")
doc.close()

image = Image.open(io.BytesIO(img_bytes))
img_array = np.array(image)

print(f"Image size: {image.size}")
print("Running OCR (high resolution)...")
results = reader.readtext(img_array, detail=1, paragraph=False)

print(f"\nFound {len(results)} text elements")
print("\n" + "=" * 60)
print("ALL TEXT (filtered by confidence > 0.4):")
print("=" * 60)

all_text = []
for (bbox, text, conf) in results:
    if conf > 0.4:
        all_text.append(text)
        print(f"[{conf:.2f}] {text}")

# Look for patterns
combined = " ".join(all_text)
print("\n" + "=" * 60)
print("SEARCHING FOR PATTERNS:")
print("=" * 60)

# Look for any numbers that could be elevations
elevations = re.findall(r'\b\d{3,4}\.\d{1,2}\b', combined)
print(f"Potential elevations: {elevations[:20]}")

# Look for anything with MH, CB, etc
structure_like = re.findall(r'\b[A-Z]{1,4}[\-\s]?\d+\b', combined)
print(f"Potential structure IDs: {structure_like[:20]}")

# Look for RIM, IE, INV
keywords = re.findall(r'\b(RIM|TOP|IE|INV|STA|ELEV)\b', combined, re.IGNORECASE)
print(f"Keywords found: {set(keywords)}")

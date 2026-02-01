"""Debug script to see raw OCR output"""

import fitz
import easyocr
import numpy as np
from PIL import Image
import io

print("Loading OCR...")
reader = easyocr.Reader(['en'], gpu=False, verbose=False)

doc = fitz.open("input.pdf")
page = doc[0]
mat = fitz.Matrix(3.0, 3.0)
pix = page.get_pixmap(matrix=mat)
img_bytes = pix.tobytes("png")
doc.close()

image = Image.open(io.BytesIO(img_bytes))
img_array = np.array(image)

print("Running OCR...")
results = reader.readtext(img_array)

print("\n" + "=" * 60)
print("ALL EXTRACTED TEXT (sorted by position):")
print("=" * 60)

# Sort by Y position (top to bottom), then X (left to right)
sorted_results = sorted(results, key=lambda x: (x[0][0][1], x[0][0][0]))

for (bbox, text, conf) in sorted_results:
    if conf > 0.3:
        print(f"[{conf:.2f}] {text}")

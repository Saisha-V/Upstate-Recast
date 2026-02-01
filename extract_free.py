"""
Free local structure extractor using EasyOCR.
Comprehensive extraction with OCR noise tolerance.
"""

import fitz
import easyocr
import re
import json
import uuid
import numpy as np
from PIL import Image
import io

print("Loading OCR model...")
reader = easyocr.Reader(['en'], gpu=False, verbose=False)


def clean_ocr_number(text):
    """Clean OCR errors in numbers."""
    text = text.replace('O', '0').replace('o', '0')
    text = text.replace('l', '1').replace('I', '1').replace('|', '1')
    text = text.replace('?', '7').replace('R', '8').replace('B', '8')
    text = text.replace('S', '5').replace('s', '5')
    return text


def parse_elevation(match_text):
    """Parse elevation from OCR text."""
    cleaned = clean_ocr_number(match_text)
    cleaned = re.sub(r'[^\d.]', '', cleaned)
    try:
        val = float(cleaned)
        if 500 < val < 700:  # Reasonable elevation range for this drawing
            return val
    except:
        pass
    return None


def extract_structures(pdf_path: str) -> dict:
    doc = fitz.open(pdf_path)
    page = doc[0]

    mat = fitz.Matrix(4.0, 4.0)
    pix = page.get_pixmap(matrix=mat)
    img_bytes = pix.tobytes("png")
    doc.close()

    image = Image.open(io.BytesIO(img_bytes))
    img_array = np.array(image)

    print(f"Running OCR on {image.size[0]}x{image.size[1]} image...")
    results = reader.readtext(img_array)

    text_blocks = []
    for (bbox, text, conf) in results:
        if conf > 0.30:
            x_center = (bbox[0][0] + bbox[2][0]) / 2
            y_center = (bbox[0][1] + bbox[2][1]) / 2
            text_blocks.append({
                'text': text,
                'x': x_center,
                'y': y_center,
                'conf': conf
            })

    print(f"Found {len(text_blocks)} text elements")

    # Patterns with OCR tolerance
    rim_pattern = re.compile(r'RIM[\s:=]*(\d{2,3}[\d\.?OR]*\d{1,2})', re.IGNORECASE)
    ie_out_pattern = re.compile(r'(?:IE\s*)?OUT[\s:=\.]*(\d{2,3}[\d\.?OR]*\d{1,2})', re.IGNORECASE)
    ie_in_pattern = re.compile(r'(?:IE\s*)?IN[\s:;=]*(\d{2,3}[\d\.?OR]*\d{1,2})', re.IGNORECASE)

    structures = {}  # Use dict to avoid duplicates

    # Find all RIM callouts - each indicates a structure
    for block in text_blocks:
        text = block['text']
        rim_match = rim_pattern.search(text)

        if rim_match:
            rim_val = parse_elevation(rim_match.group(1))
            if rim_val is None:
                continue

            # Look for structure ID nearby
            PROXIMITY = 350
            nearby_blocks = [block]
            for other in text_blocks:
                if other != block:
                    dist = ((other['x'] - block['x'])**2 + (other['y'] - block['y'])**2) ** 0.5
                    if dist < PROXIMITY:
                        nearby_blocks.append(other)

            nearby_text = " ".join([b['text'] for b in nearby_blocks])

            # Find structure ID - very flexible patterns
            struct_id = None
            struct_type = None

            # Check for (A1), (D1), (A2), etc.
            paren_match = re.search(r'\(([ADad][lI1]\d*|[ADad]\d+)\)', nearby_text)
            if paren_match:
                struct_id = paren_match.group(1).upper()
                struct_id = struct_id.replace('l', '1').replace('I', '1')

            # Check for CB patterns
            if not struct_id:
                cb_match = re.search(r'(?:EX\s*)?(CB\d+)', nearby_text, re.IGNORECASE)
                if cb_match:
                    struct_id = cb_match.group(1).upper()

            # Check for standalone A1, D1, etc.
            if not struct_id:
                standalone = re.search(r'(?:^|\s)([ADad][1lI]\d*)(?:\s|$|[^0-9])', nearby_text)
                if standalone:
                    struct_id = standalone.group(1).upper()
                    struct_id = struct_id.replace('l', '1').replace('I', '1')

            if struct_id:
                # Normalize ID
                struct_id = struct_id.replace('l', '1').replace('I', '1')

                # Get IE values
                ie_in = None
                ie_out = None

                in_match = ie_in_pattern.search(nearby_text)
                if in_match:
                    ie_in = parse_elevation(in_match.group(1))

                out_match = ie_out_pattern.search(nearby_text)
                if out_match:
                    ie_out = parse_elevation(out_match.group(1))

                # Determine type
                if 'CB' in struct_id:
                    struct_type = 'Catch Basin'
                elif struct_id.startswith('A'):
                    struct_type = 'Junction Box'
                elif struct_id.startswith('D'):
                    struct_type = 'Drain Inlet'
                else:
                    struct_type = 'Structure'

                # Add or update
                if struct_id not in structures:
                    structures[struct_id] = {
                        'structureId': struct_id,
                        'structureType': struct_type,
                        'systemType': 'Storm',
                        'sourcePageNumber': 1,
                        'rimElevation': rim_val,
                        'invertIn': ie_in,
                        'invertOut': ie_out,
                        'station': None
                    }
                else:
                    # Update with new data if we have it
                    if rim_val and not structures[struct_id]['rimElevation']:
                        structures[struct_id]['rimElevation'] = rim_val
                    if ie_in and not structures[struct_id]['invertIn']:
                        structures[struct_id]['invertIn'] = ie_in
                    if ie_out and not structures[struct_id]['invertOut']:
                        structures[struct_id]['invertOut'] = ie_out

    # Also search for explicit structure callouts without RIM nearby
    for block in text_blocks:
        text = block['text']

        # EX CB patterns
        ex_match = re.search(r'EX\s*C[BH](\d+)', text, re.IGNORECASE)
        if ex_match:
            struct_id = f"EXCB{ex_match.group(1)}"
            if struct_id not in structures:
                PROXIMITY = 300
                nearby_text = text
                for other in text_blocks:
                    if other != block:
                        dist = ((other['x'] - block['x'])**2 + (other['y'] - block['y'])**2) ** 0.5
                        if dist < PROXIMITY:
                            nearby_text += " " + other['text']

                rim_val = None
                rim_match = rim_pattern.search(nearby_text)
                if rim_match:
                    rim_val = parse_elevation(rim_match.group(1))

                ie_in = None
                in_match = ie_in_pattern.search(nearby_text)
                if in_match:
                    ie_in = parse_elevation(in_match.group(1))

                ie_out = None
                out_match = ie_out_pattern.search(nearby_text)
                if out_match:
                    ie_out = parse_elevation(out_match.group(1))

                structures[struct_id] = {
                    'structureId': struct_id,
                    'structureType': 'Existing Catch Basin',
                    'systemType': 'Storm',
                    'sourcePageNumber': 1,
                    'rimElevation': rim_val,
                    'invertIn': ie_in,
                    'invertOut': ie_out,
                    'station': None
                }

        # (A1), (D1) patterns
        paren_match = re.search(r'\(([ADad][lI1])\)', text)
        if paren_match:
            struct_id = paren_match.group(1).upper().replace('l', '1').replace('I', '1')
            if struct_id not in structures:
                PROXIMITY = 350
                nearby_text = text
                for other in text_blocks:
                    if other != block:
                        dist = ((other['x'] - block['x'])**2 + (other['y'] - block['y'])**2) ** 0.5
                        if dist < PROXIMITY:
                            nearby_text += " " + other['text']

                rim_val = None
                rim_match = rim_pattern.search(nearby_text)
                if rim_match:
                    rim_val = parse_elevation(rim_match.group(1))

                ie_in = None
                in_match = ie_in_pattern.search(nearby_text)
                if in_match:
                    ie_in = parse_elevation(in_match.group(1))

                ie_out = None
                out_match = ie_out_pattern.search(nearby_text)
                if out_match:
                    ie_out = parse_elevation(out_match.group(1))

                struct_type = 'Junction Box' if struct_id.startswith('A') else 'Drain Inlet'

                structures[struct_id] = {
                    'structureId': struct_id,
                    'structureType': struct_type,
                    'systemType': 'Storm',
                    'sourcePageNumber': 1,
                    'rimElevation': rim_val,
                    'invertIn': ie_in,
                    'invertOut': ie_out,
                    'station': None
                }

    # Convert to list and sort
    struct_list = list(structures.values())

    def sort_key(s):
        sid = s['structureId']
        prefix = sid.rstrip('0123456789')
        num_match = re.search(r'\d+', sid)
        num = int(num_match.group()) if num_match else 0
        return (prefix, num)

    struct_list.sort(key=sort_key)

    output = {
        'projectId': str(uuid.uuid4()),
        'sourceFile': pdf_path,
        'pageNumber': 1,
        'structures': struct_list
    }

    return output


if __name__ == "__main__":
    print("=" * 60)
    print("Structure Extractor - Free Local OCR")
    print("=" * 60)

    result = extract_structures("input.pdf")

    print("\n" + "=" * 60)
    print("EXTRACTED DATA:")
    print("=" * 60)
    print(json.dumps(result, indent=2))

    with open("output.json", "w") as f:
        json.dump(result, f, indent=2)

    print(f"\nSaved to: output.json")
    print(f"Total structures found: {len(result['structures'])}")

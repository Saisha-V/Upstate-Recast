"""
Simple Claude-based structure extractor for civil plan PDFs.
Extracts structure data and outputs JSON.
"""

import fitz
import base64
import json
import requests
import uuid


def extract_structures(pdf_path: str) -> dict:
    # Open PDF and render page as image
    doc = fitz.open(pdf_path)
    page = doc[0]

    # Render at 2x for better quality
    mat = fitz.Matrix(2.0, 2.0)
    pix = page.get_pixmap(matrix=mat)
    img_bytes = pix.tobytes("png")
    img_base64 = base64.b64encode(img_bytes).decode("utf-8")
    doc.close()

    # Prompt for structure extraction
    prompt = """Analyze this civil engineering plan drawing and extract ALL drainage structures.

For EACH structure you find, extract:
- structureId: The ID label (e.g., MH-1, CB-3, JB-5, A3, etc.)
- structureType: Type of structure (Manhole, Catch Basin, Curb Inlet, Junction Box, Headwall, etc.)
- systemType: "Storm" or "Sanitary" if explicitly indicated, otherwise null
- rimElevation: RIM or TOP elevation value (number or null)
- invertIn: IE IN or INV IN elevation (number or null)
- invertOut: IE OUT or INV OUT elevation (number or null)
- station: STA value if present (string like "12+50.00" or null)

Look for these keywords:
- Structure IDs: MH, CB, CI, JB, HW, FES, DMH, SMH, STMH (followed by numbers/letters)
- Elevations: RIM, TOP, IE, INV, INVERT with IN/OUT qualifiers
- Stations: STA, STATION

Return ONLY valid JSON in this exact format (no markdown, no explanation):
{
  "structures": [
    {
      "structureId": "MH-1",
      "structureType": "Manhole",
      "systemType": "Storm",
      "rimElevation": 452.50,
      "invertIn": 448.20,
      "invertOut": 447.80,
      "station": "12+50.00"
    }
  ]
}

Use null for any missing values. Extract ALL structures visible in the drawing."""

    # Call Claude API
    payload = {
        "model": "claude-sonnet-4-20250514",
        "max_tokens": 4096,
        "messages": [{
            "role": "user",
            "content": [
                {"type": "text", "text": prompt},
                {
                    "type": "image",
                    "source": {
                        "type": "base64",
                        "media_type": "image/png",
                        "data": img_base64
                    }
                }
            ]
        }]
    }

    print("Sending to Claude API...")
    response = requests.post(
        "https://api.anthropic.com/v1/messages",
        headers={
            "x-api-key": API_KEY,
            "anthropic-version": "2023-06-01",
            "content-type": "application/json"
        },
        json=payload,
        timeout=120
    )

    if response.status_code != 200:
        print(f"API Error: {response.status_code}")
        print(response.text)
        return None

    result = response.json()
    raw_text = result["content"][0]["text"]

    # Parse JSON from response
    try:
        # Try to extract JSON if wrapped in markdown
        if "```json" in raw_text:
            raw_text = raw_text.split("```json")[1].split("```")[0]
        elif "```" in raw_text:
            raw_text = raw_text.split("```")[1].split("```")[0]

        extracted = json.loads(raw_text.strip())
    except json.JSONDecodeError as e:
        print(f"JSON parse error: {e}")
        print(f"Raw response:\n{raw_text}")
        return None

    # Build final output
    output = {
        "projectId": str(uuid.uuid4()),
        "sourceFile": pdf_path,
        "pageNumber": 1,
        "structures": extracted.get("structures", [])
    }

    return output


if __name__ == "__main__":
    print("Extracting structures from input.pdf...")
    result = extract_structures("input.pdf")

    if result:
        print("\n" + "=" * 60)
        print("EXTRACTED DATA:")
        print("=" * 60)
        print(json.dumps(result, indent=2))

        # Save to file
        with open("output.json", "w") as f:
            json.dump(result, f, indent=2)
        print(f"\nSaved to: output.json")
        print(f"Total structures found: {len(result['structures'])}")
    else:
        print("Extraction failed.")

"""
Phase-1 PDF Structure Extractor for Civil Plan Drawings
========================================================
Extracts sewer/storm STRUCTURE data only (no pipes, no sizing, no hydraulics).

Uses OCR + text parsing (regex + proximity) to detect and extract:
- Structure IDs (MH, CB, CI, JB, HW, RIM)
- RIM elevations
- Invert In/Out elevations
- Station data
- System type (Storm/Sanitary)

OCR Backends:
- Native PDF text extraction (default)
- Tesseract OCR (if installed)
- Claude API OCR (hybrid mode - uses API for OCR only, local parsing)
"""

import fitz  # PyMuPDF
import re
import json
import uuid
import base64
import os
from dataclasses import dataclass, asdict, field
from typing import Optional, List, Dict, Tuple, Any
from pathlib import Path

# Optional dependencies
try:
    import pytesseract
    from PIL import Image
    import io
    TESSERACT_AVAILABLE = True
except ImportError:
    TESSERACT_AVAILABLE = False

try:
    import requests
    REQUESTS_AVAILABLE = True
except ImportError:
    REQUESTS_AVAILABLE = False


# =============================================================================
# Configuration
# =============================================================================

# Structure type keywords (expandable)
STRUCTURE_KEYWORDS = {
    'MH': 'Manhole',
    'CB': 'Catch Basin',
    'CI': 'Curb Inlet',
    'JB': 'Junction Box',
    'HW': 'Headwall',
    'FES': 'Flared End Section',
    'DMH': 'Drop Manhole',
    'SMH': 'Sanitary Manhole',
    'STMH': 'Storm Manhole',
    'RCP': 'Reinforced Concrete Pipe',
    'INLET': 'Inlet',
    'DI': 'Drop Inlet',
    'YI': 'Yard Inlet',
}

# Proximity threshold for associating values with structures (in PDF points)
PROXIMITY_THRESHOLD = 200


# =============================================================================
# Data Classes
# =============================================================================

@dataclass
class TextBlock:
    """Represents a text block with position information."""
    text: str
    x0: float
    y0: float
    x1: float
    y1: float
    page_num: int

    @property
    def center_x(self) -> float:
        return (self.x0 + self.x1) / 2

    @property
    def center_y(self) -> float:
        return (self.y0 + self.y1) / 2


@dataclass
class Structure:
    """Represents an extracted structure."""
    structureId: str
    structureType: str
    systemType: Optional[str] = None
    sourcePageNumber: int = 0
    rimElevation: Optional[float] = None
    invertIn: Optional[float] = None
    invertOut: Optional[float] = None
    station: Optional[str] = None
    rawContext: Optional[str] = field(default=None, repr=False)

    def to_dict(self) -> dict:
        d = {k: v for k, v in asdict(self).items() if k != 'rawContext'}
        return d


# =============================================================================
# Regex Patterns
# =============================================================================

class PatternLibrary:
    """Collection of regex patterns for civil plan extraction."""

    # Structure ID patterns - very flexible for OCR noise
    # Matches: MH-1, MH1, MH 1, MH-A3, CB-12, JB 12, etc.
    STRUCTURE_ID = re.compile(
        r'\b(MH|CB|CI|JB|HW|FES|DMH|SMH|STMH|DI|YI)[\s\-\.#]*([A-Z]?\d+[A-Z]?(?:\.\d+)?|\d+[A-Z]?)\b',
        re.IGNORECASE
    )

    # Alternative structure patterns for noisy OCR
    STRUCTURE_ID_ALT = re.compile(
        r'\b(?:MANHOLE|CATCH\s*BASIN|INLET|JUNCTION)[\s\-#]*([A-Z]?\d+[A-Z]?)\b',
        re.IGNORECASE
    )

    # RIM elevation patterns - very flexible
    # Matches: RIM=123.45, RIM 123.45, RIM: 123.45, R=123.45, RIM EL. 123.45, TOP 123.45
    RIM_ELEVATION = re.compile(
        r'(?:RIM|R(?:IM)?|TOP)[\s:=\.]*(?:EL(?:EV)?\.?[\s:=]*)?(\d{2,4}\.?\d{0,2})',
        re.IGNORECASE
    )

    # Invert patterns - very flexible for civil drawings
    # IE, INV, INVERT variations with IN/OUT qualifiers
    INVERT_IN = re.compile(
        r'(?:I\.?E\.?|INV(?:ERT)?)\s*[\(\[]?\s*(?:IN|INLET|I)\s*[\)\]]?\s*[=:\s]*(\d{2,4}\.\d{1,2})',
        re.IGNORECASE
    )

    INVERT_OUT = re.compile(
        r'(?:I\.?E\.?|INV(?:ERT)?)\s*[\(\[]?\s*(?:OUT|OUTLET|O)\s*[\)\]]?\s*[=:\s]*(\d{2,4}\.\d{1,2})',
        re.IGNORECASE
    )

    # Generic invert (no direction) - look for IE followed by number
    INVERT_GENERIC = re.compile(
        r'(?:I\.?E\.?|INV(?:ERT)?)[\s:=]*(\d{2,4}\.\d{1,2})',
        re.IGNORECASE
    )

    # Multiple inverts - common tabular format
    # Matches: 123.45 / 124.56 or 123.45 124.56
    INVERT_PAIR = re.compile(
        r'(\d{2,4}\.\d{1,2})\s*[/\\,\s]+\s*(\d{2,4}\.\d{1,2})',
    )

    # Station patterns
    STATION = re.compile(
        r'(?:STA\.?|STATION)[\s:=]*(\d+\+\d{2,4}\.?\d{0,2})',
        re.IGNORECASE
    )

    # Elevation value (standalone - for proximity matching)
    ELEVATION_VALUE = re.compile(r'\b(\d{2,4}\.\d{1,2})\b')

    # System type detection
    SYSTEM_STORM = re.compile(r'\b(?:STORM|STM|SD|STORM\s*DRAIN)\b', re.IGNORECASE)
    SYSTEM_SANITARY = re.compile(r'\b(?:SANITARY|SAN|SS|SANITARY\s*SEWER)\b', re.IGNORECASE)


# =============================================================================
# OCR Backends
# =============================================================================

class OCRBackend:
    """Base class for OCR backends."""

    def extract_text(self, page: fitz.Page, page_num: int) -> Tuple[str, List[TextBlock]]:
        """Extract text and positioned blocks from a page."""
        raise NotImplementedError


class NativeTextBackend(OCRBackend):
    """Uses PyMuPDF's native text extraction."""

    def extract_text(self, page: fitz.Page, page_num: int) -> Tuple[str, List[TextBlock]]:
        full_text = page.get_text()
        blocks = []

        text_dict = page.get_text("dict", flags=fitz.TEXT_PRESERVE_WHITESPACE)
        for block in text_dict.get("blocks", []):
            if block.get("type") == 0:
                for line in block.get("lines", []):
                    line_text = ""
                    line_bbox = [float('inf'), float('inf'), 0, 0]
                    for span in line.get("spans", []):
                        text = span.get("text", "").strip()
                        if text:
                            line_text += " " + text
                            bbox = span.get("bbox", [0, 0, 0, 0])
                            line_bbox[0] = min(line_bbox[0], bbox[0])
                            line_bbox[1] = min(line_bbox[1], bbox[1])
                            line_bbox[2] = max(line_bbox[2], bbox[2])
                            line_bbox[3] = max(line_bbox[3], bbox[3])

                    if line_text.strip():
                        blocks.append(TextBlock(
                            text=line_text.strip(),
                            x0=line_bbox[0],
                            y0=line_bbox[1],
                            x1=line_bbox[2],
                            y1=line_bbox[3],
                            page_num=page_num
                        ))

        return full_text, blocks


class TesseractBackend(OCRBackend):
    """Uses Tesseract OCR via pytesseract."""

    def __init__(self, dpi: int = 300):
        if not TESSERACT_AVAILABLE:
            raise RuntimeError("pytesseract/PIL not installed")
        self.dpi = dpi

    def extract_text(self, page: fitz.Page, page_num: int) -> Tuple[str, List[TextBlock]]:
        # Render page at higher DPI for better OCR
        zoom = self.dpi / 72
        mat = fitz.Matrix(zoom, zoom)
        pix = page.get_pixmap(matrix=mat)
        img_bytes = pix.tobytes("png")
        image = Image.open(io.BytesIO(img_bytes))

        # Get full text
        full_text = pytesseract.image_to_string(image)

        # Get text with bounding boxes
        ocr_data = pytesseract.image_to_data(image, output_type=pytesseract.Output.DICT)

        blocks = []
        n_boxes = len(ocr_data['text'])

        # Group words into lines
        current_line = []
        current_line_num = -1

        for i in range(n_boxes):
            text = ocr_data['text'][i].strip()
            conf = int(ocr_data['conf'][i])
            line_num = ocr_data['line_num'][i]

            if current_line_num != line_num and current_line:
                # Flush current line
                line_text = " ".join(w['text'] for w in current_line)
                if line_text.strip():
                    x0 = min(w['x0'] for w in current_line) / zoom
                    y0 = min(w['y0'] for w in current_line) / zoom
                    x1 = max(w['x1'] for w in current_line) / zoom
                    y1 = max(w['y1'] for w in current_line) / zoom
                    blocks.append(TextBlock(
                        text=line_text,
                        x0=x0, y0=y0, x1=x1, y1=y1,
                        page_num=page_num
                    ))
                current_line = []

            current_line_num = line_num

            if text and conf > 30:
                current_line.append({
                    'text': text,
                    'x0': ocr_data['left'][i],
                    'y0': ocr_data['top'][i],
                    'x1': ocr_data['left'][i] + ocr_data['width'][i],
                    'y1': ocr_data['top'][i] + ocr_data['height'][i],
                })

        # Flush last line
        if current_line:
            line_text = " ".join(w['text'] for w in current_line)
            if line_text.strip():
                x0 = min(w['x0'] for w in current_line) / zoom
                y0 = min(w['y0'] for w in current_line) / zoom
                x1 = max(w['x1'] for w in current_line) / zoom
                y1 = max(w['y1'] for w in current_line) / zoom
                blocks.append(TextBlock(
                    text=line_text,
                    x0=x0, y0=y0, x1=x1, y1=y1,
                    page_num=page_num
                ))

        return full_text, blocks


class ClaudeOCRBackend(OCRBackend):
    """Uses Claude API for OCR, then local parsing."""

    def __init__(self, api_key: Optional[str] = None):
        if not REQUESTS_AVAILABLE:
            raise RuntimeError("requests library not installed")
        self.api_key = api_key or os.getenv("CLAUDE_API_KEY")
        if not self.api_key:
            raise RuntimeError("CLAUDE_API_KEY not set")

    def extract_text(self, page: fitz.Page, page_num: int) -> Tuple[str, List[TextBlock]]:
        # Render page to image
        mat = fitz.Matrix(2.0, 2.0)  # 2x zoom
        pix = page.get_pixmap(matrix=mat)
        img_bytes = pix.tobytes("png")
        img_base64 = base64.b64encode(img_bytes).decode("utf-8")

        # Call Claude API for text extraction only
        prompt = """Extract ALL text visible in this civil engineering drawing image.
Focus on:
- Structure labels (MH, CB, CI, JB, etc. with their numbers)
- Elevation values (RIM, IE IN, IE OUT values)
- Station numbers (STA)
- Any numeric values near structures

Return the raw text as you see it, preserving spatial relationships where possible.
Group related text together (e.g., a structure ID with its elevations).
Format each structure group on its own line."""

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

        response = requests.post(
            "https://api.anthropic.com/v1/messages",
            headers={
                "x-api-key": self.api_key,
                "anthropic-version": "2023-06-01",
                "content-type": "application/json"
            },
            json=payload,
            timeout=60
        )

        if response.status_code != 200:
            raise RuntimeError(f"Claude API error: {response.status_code} - {response.text}")

        result = response.json()
        full_text = result["content"][0]["text"]

        # Create pseudo-blocks from lines (no real position data)
        blocks = []
        for i, line in enumerate(full_text.split('\n')):
            line = line.strip()
            if line:
                blocks.append(TextBlock(
                    text=line,
                    x0=0, y0=i * 20,  # Pseudo positions
                    x1=500, y1=(i + 1) * 20,
                    page_num=page_num
                ))

        return full_text, blocks


# =============================================================================
# Structure Detection
# =============================================================================

def calculate_distance(block1: TextBlock, block2: TextBlock) -> float:
    """Calculate distance between text blocks."""
    dx = block1.center_x - block2.center_x
    dy = block1.center_y - block2.center_y
    return (dx**2 + dy**2) ** 0.5


def detect_page_system_type(full_text: str) -> Optional[str]:
    """Detect system type from page content."""
    text_upper = full_text.upper()

    storm_count = len(PatternLibrary.SYSTEM_STORM.findall(text_upper))
    san_count = len(PatternLibrary.SYSTEM_SANITARY.findall(text_upper))

    if storm_count > san_count:
        return "Storm"
    elif san_count > storm_count:
        return "Sanitary"
    return None


def parse_elevation(value: str) -> Optional[float]:
    """Parse elevation string to float, handling OCR noise."""
    if not value:
        return None

    # Clean OCR errors
    cleaned = value.replace('O', '0').replace('o', '0')
    cleaned = cleaned.replace('l', '1').replace('I', '1').replace('|', '1')
    cleaned = cleaned.replace('S', '5').replace('B', '8')
    cleaned = re.sub(r'[^\d.]', '', cleaned)

    # Handle multiple decimals
    parts = cleaned.split('.')
    if len(parts) > 2:
        cleaned = parts[0] + '.' + ''.join(parts[1:])

    try:
        elev = float(cleaned)
        if 10 < elev < 10000:
            return round(elev, 2)
    except ValueError:
        pass

    return None


def extract_from_context(context: str, structure: Structure) -> None:
    """Extract elevation data from a context string."""
    # Try RIM
    rim_match = PatternLibrary.RIM_ELEVATION.search(context)
    if rim_match and structure.rimElevation is None:
        structure.rimElevation = parse_elevation(rim_match.group(1))

    # Try specific IN/OUT patterns
    in_match = PatternLibrary.INVERT_IN.search(context)
    if in_match and structure.invertIn is None:
        structure.invertIn = parse_elevation(in_match.group(1))

    out_match = PatternLibrary.INVERT_OUT.search(context)
    if out_match and structure.invertOut is None:
        structure.invertOut = parse_elevation(out_match.group(1))

    # If we only found generic inverts, try pair pattern
    if structure.invertIn is None or structure.invertOut is None:
        # Look for two elevations that might be IN/OUT
        elevations = PatternLibrary.ELEVATION_VALUE.findall(context)
        parsed_elevs = [parse_elevation(e) for e in elevations]
        parsed_elevs = [e for e in parsed_elevs if e is not None]

        # Filter out RIM if we found it
        if structure.rimElevation and structure.rimElevation in parsed_elevs:
            parsed_elevs = [e for e in parsed_elevs if abs(e - structure.rimElevation) > 0.01]

        # If we have exactly 2, assume IN/OUT (lower is typically OUT)
        if len(parsed_elevs) >= 2:
            parsed_elevs.sort(reverse=True)
            if structure.invertIn is None:
                structure.invertIn = parsed_elevs[0]
            if structure.invertOut is None and len(parsed_elevs) > 1:
                structure.invertOut = parsed_elevs[1]

    # Station
    sta_match = PatternLibrary.STATION.search(context)
    if sta_match and structure.station is None:
        structure.station = sta_match.group(1)


def extract_structures_from_blocks(blocks: List[TextBlock],
                                   page_num: int,
                                   page_system: Optional[str]) -> List[Structure]:
    """Extract structures using proximity-based matching."""
    structures = []
    structure_blocks = []

    # Find all structure labels
    for block in blocks:
        match = PatternLibrary.STRUCTURE_ID.search(block.text)
        if match:
            structure_blocks.append((block, match))
            continue

        # Try alternative patterns
        alt_match = PatternLibrary.STRUCTURE_ID_ALT.search(block.text)
        if alt_match:
            # Map full names to abbreviations
            text_upper = block.text.upper()
            if 'MANHOLE' in text_upper:
                abbrev = 'MH'
            elif 'CATCH' in text_upper:
                abbrev = 'CB'
            elif 'INLET' in text_upper:
                abbrev = 'CI'
            elif 'JUNCTION' in text_upper:
                abbrev = 'JB'
            else:
                abbrev = 'STR'

            # Create a pseudo match result
            class PseudoMatch:
                def group(self, n):
                    if n == 1:
                        return abbrev
                    return alt_match.group(1)

            structure_blocks.append((block, PseudoMatch()))

    # Process each structure
    for struct_block, match in structure_blocks:
        type_abbrev = match.group(1).upper()
        id_num = match.group(2)
        full_id = f"{type_abbrev}-{id_num}"
        struct_type = STRUCTURE_KEYWORDS.get(type_abbrev, type_abbrev)

        structure = Structure(
            structureId=full_id,
            structureType=struct_type,
            systemType=page_system,
            sourcePageNumber=page_num
        )

        # Gather nearby text
        nearby_text = struct_block.text
        for block in blocks:
            if block != struct_block:
                dist = calculate_distance(struct_block, block)
                if dist < PROXIMITY_THRESHOLD:
                    nearby_text += " " + block.text

        structure.rawContext = nearby_text
        extract_from_context(nearby_text, structure)
        structures.append(structure)

    return structures


def extract_structures_from_text(full_text: str, page_num: int) -> List[Structure]:
    """Line-by-line fallback extraction."""
    structures = []
    lines = full_text.split('\n')
    page_system = detect_page_system_type(full_text)

    for i, line in enumerate(lines):
        line = line.strip()
        if not line:
            continue

        match = PatternLibrary.STRUCTURE_ID.search(line)
        if not match:
            match = PatternLibrary.STRUCTURE_ID_ALT.search(line)
            if match:
                text_upper = line.upper()
                if 'MANHOLE' in text_upper:
                    abbrev = 'MH'
                elif 'CATCH' in text_upper:
                    abbrev = 'CB'
                elif 'INLET' in text_upper:
                    abbrev = 'CI'
                else:
                    continue

                class PseudoMatch:
                    def group(self, n):
                        if n == 1:
                            return abbrev
                        return match.group(1)
                match = PseudoMatch()
            else:
                continue

        type_abbrev = match.group(1).upper()
        id_num = match.group(2)
        full_id = f"{type_abbrev}-{id_num}"

        structure = Structure(
            structureId=full_id,
            structureType=STRUCTURE_KEYWORDS.get(type_abbrev, type_abbrev),
            systemType=page_system,
            sourcePageNumber=page_num
        )

        # Use current line + next few lines as context
        context = " ".join(lines[i:min(i + 5, len(lines))])
        extract_from_context(context, structure)
        structures.append(structure)

    return structures


def deduplicate_structures(structures: List[Structure]) -> List[Structure]:
    """Remove duplicates, keeping most complete entries."""
    seen = {}

    for struct in structures:
        key = (struct.structureId.upper(), struct.sourcePageNumber)

        if key not in seen:
            seen[key] = struct
        else:
            existing = seen[key]
            existing_fields = sum(1 for v in [existing.rimElevation, existing.invertIn,
                                               existing.invertOut, existing.station] if v is not None)
            new_fields = sum(1 for v in [struct.rimElevation, struct.invertIn,
                                          struct.invertOut, struct.station] if v is not None)

            if new_fields > existing_fields:
                seen[key] = struct

    return list(seen.values())


# =============================================================================
# Main Extraction Pipeline
# =============================================================================

def extract_structures_from_pdf(pdf_path: str,
                                ocr_backend: str = "native",
                                api_key: Optional[str] = None,
                                verbose: bool = False) -> Dict[str, Any]:
    """
    Main extraction function.

    Args:
        pdf_path: Path to input PDF
        ocr_backend: "native", "tesseract", or "claude"
        api_key: Claude API key (only for claude backend)
        verbose: Print progress info

    Returns:
        Dictionary with extracted structure data
    """
    pdf_path = Path(pdf_path)
    if not pdf_path.exists():
        raise FileNotFoundError(f"PDF not found: {pdf_path}")

    # Select OCR backend
    if ocr_backend == "tesseract":
        if not TESSERACT_AVAILABLE:
            raise RuntimeError("Tesseract backend requires pytesseract and Pillow")
        backend = TesseractBackend()
    elif ocr_backend == "claude":
        backend = ClaudeOCRBackend(api_key)
    else:
        backend = NativeTextBackend()

    doc = fitz.open(str(pdf_path))
    total_pages = doc.page_count

    all_structures = []
    page_results = []

    for page_num in range(1, total_pages + 1):
        page = doc[page_num - 1]

        if verbose:
            print(f"Processing page {page_num}/{total_pages}...")

        # Extract text
        full_text, blocks = backend.extract_text(page, page_num)

        # Detect system type for page
        page_system = detect_page_system_type(full_text)

        # Extract structures
        structures = []
        if blocks:
            structures = extract_structures_from_blocks(blocks, page_num, page_system)

        # Fallback line-by-line
        fallback = extract_structures_from_text(full_text, page_num)

        # Merge and dedupe
        page_structures = deduplicate_structures(structures + fallback)

        if page_structures:
            page_results.append({
                "pageNumber": page_num,
                "structures": [s.to_dict() for s in page_structures]
            })
            all_structures.extend(page_structures)

    doc.close()

    # Global deduplication (same structure across pages keeps first occurrence)
    global_structures = deduplicate_structures(all_structures)

    output = {
        "projectId": str(uuid.uuid4()),
        "sourceFile": pdf_path.name,
        "totalPages": total_pages,
        "extractionMethod": f"OCR({ocr_backend})+Regex+Proximity",
        "totalStructuresFound": len(global_structures),
        "pages": page_results
    }

    return output


def extract_to_json(pdf_path: str,
                    output_path: Optional[str] = None,
                    **kwargs) -> str:
    """Extract and save to JSON file."""
    result = extract_structures_from_pdf(pdf_path, **kwargs)

    if output_path is None:
        output_path = Path(pdf_path).with_suffix('.structures.json')

    with open(output_path, 'w', encoding='utf-8') as f:
        json.dump(result, f, indent=2, ensure_ascii=False)

    return str(output_path)


# =============================================================================
# CLI
# =============================================================================

if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(
        description="Phase-1 Structure Extractor for Civil Plan PDFs"
    )
    parser.add_argument("pdf_path", help="Path to input PDF")
    parser.add_argument("-o", "--output", help="Output JSON path")
    parser.add_argument(
        "--backend",
        choices=["native", "tesseract", "claude"],
        default="native",
        help="OCR backend (default: native)"
    )
    parser.add_argument("--api-key", help="Claude API key (for claude backend)")
    parser.add_argument("--print", action="store_true", dest="print_output",
                        help="Print JSON to stdout")
    parser.add_argument("-v", "--verbose", action="store_true", help="Verbose output")

    args = parser.parse_args()

    print(f"Processing: {args.pdf_path}")
    print(f"Backend: {args.backend}")

    if args.backend == "tesseract" and not TESSERACT_AVAILABLE:
        print("Error: Tesseract backend requires pytesseract and Pillow")
        print("Install: pip install pytesseract Pillow")
        print("Also install Tesseract OCR: https://github.com/tesseract-ocr/tesseract")
        exit(1)

    try:
        result = extract_structures_from_pdf(
            args.pdf_path,
            ocr_backend=args.backend,
            api_key=args.api_key,
            verbose=args.verbose
        )

        if args.print_output:
            print(json.dumps(result, indent=2))

        output_file = extract_to_json(
            args.pdf_path,
            args.output,
            ocr_backend=args.backend,
            api_key=args.api_key
        )
        print(f"Output: {output_file}")
        print(f"Structures found: {result['totalStructuresFound']}")

    except Exception as e:
        print(f"Error: {e}")
        raise

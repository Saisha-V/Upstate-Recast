# Upstate Recast - Workflow Documentation

## Overview

This application extracts drainage/sewer structure data from civil engineering PDF plans and outputs structured JSON. It uses OCR and regex pattern matching to identify structures (manholes, catch basins, etc.) and their associated elevations.

---

## Input/Output Summary

| Type | File | Format |
|------|------|--------|
| **Input** | `input.pdf` | Civil engineering plan drawing (PDF) |
| **Output** | `output.json` | Structured JSON with extracted data |

---

## Data Flow Diagram

```
┌─────────────────────────────────────────────────────────────┐
│                    INPUT: input.pdf                         │
│           (Civil Engineering Plan Drawing)                  │
└────────────────────────┬────────────────────────────────────┘
                         │
                         ▼
        ┌────────────────────────────────────┐
        │   Step 1: PDF Processing           │
        │   - Open PDF with PyMuPDF (fitz)   │
        │   - Extract each page              │
        │   - Render to image (2-4x zoom)    │
        └──────────────┬─────────────────────┘
                       │
                       ▼
        ┌────────────────────────────────────┐
        │   Step 2: OCR Text Extraction      │
        │                                    │
        │   Backends available:              │
        │   • NativeTextBackend (default)    │
        │   • TesseractBackend               │
        │   • ClaudeOCRBackend (API)         │
        │   • EasyOCR (extract_free.py)      │
        └──────────────┬─────────────────────┘
                       │
                       ▼
        ┌────────────────────────────────────┐
        │   Step 3: System Type Detection    │
        │                                    │
        │   Scan for keywords:               │
        │   • "STORM", "STM", "SD" → Storm   │
        │   • "SANITARY", "SAN" → Sanitary   │
        └──────────────┬─────────────────────┘
                       │
                       ▼
        ┌────────────────────────────────────┐
        │   Step 4: Structure Detection      │
        │                                    │
        │   Pattern matching for IDs:        │
        │   • MH-1, CB-3, JB-5, CI-4, etc.   │
        │   • MANHOLE-5, CATCH BASIN-2       │
        └──────────────┬─────────────────────┘
                       │
                       ▼
        ┌────────────────────────────────────┐
        │   Step 5: Proximity Analysis       │
        │                                    │
        │   Group text blocks within 200pts  │
        │   to associate structure IDs with  │
        │   their elevation values           │
        └──────────────┬─────────────────────┘
                       │
                       ▼
        ┌────────────────────────────────────┐
        │   Step 6: Data Extraction          │
        │                                    │
        │   Extract from context:            │
        │   • RIM elevation (RIM=452.50)     │
        │   • Invert In (IE IN=448.20)       │
        │   • Invert Out (IE OUT=447.80)     │
        │   • Station (STA 12+50.00)         │
        └──────────────┬─────────────────────┘
                       │
                       ▼
        ┌────────────────────────────────────┐
        │   Step 7: OCR Noise Cleaning       │
        │                                    │
        │   Fix common OCR errors:           │
        │   • O, o → 0                       │
        │   • l, I, | → 1                    │
        │   • S, s → 5                       │
        └──────────────┬─────────────────────┘
                       │
                       ▼
        ┌────────────────────────────────────┐
        │   Step 8: Deduplication            │
        │                                    │
        │   Remove duplicate entries,        │
        │   keeping the most complete one    │
        └──────────────┬─────────────────────┘
                       │
                       ▼
┌─────────────────────────────────────────────────────────────┐
│                    OUTPUT: output.json                       │
│              (Structured Extraction Results)                 │
└─────────────────────────────────────────────────────────────┘
```

---

## Entry Points

The application offers multiple extraction approaches:

| Entry Point | File | Use Case |
|-------------|------|----------|
| **Primary (Recommended)** | `phase1_structure_extractor.py` | Multi-backend OCR with regex parsing |
| **EasyOCR Local** | `extract_free.py` | Offline extraction, no API required |
| **Claude API** | `extract_structures.py` | Cloud-based Vision API extraction |
| **Legacy** | `extract.py` | Deprecated PDF processor |

### Running the Extractor

```bash
# Recommended: Phase 1 extractor with native backend
python phase1_structure_extractor.py input.pdf --backend native

# Offline: EasyOCR-based extraction
python extract_free.py

# Cloud: Claude Vision API
python extract_structures.py
```

---

## Input Format

### PDF Requirements

The input PDF should be a civil engineering drainage/sewer plan containing:

- **Structure labels**: MH, CB, CI, JB, HW, FES, DMH, SMH, etc.
- **Elevation values**: RIM, IE IN, IE OUT, TOP
- **Station numbers**: STA 12+50.00
- **System indicators**: STORM, SANITARY

### Example PDF Content

```
STORM DRAINAGE PLAN - SHEET C-5

MH-1 RIM=452.50
     IE IN=448.20
     IE OUT=447.80

CB-3 RIM 598.93 IE IN 593.70 IE OUT 593.59
```

---

## Output Format

### JSON Schema

```json
{
  "projectId": "UUID (auto-generated)",
  "sourceFile": "input.pdf",
  "pageNumber": 1,
  "structures": [
    {
      "structureId": "string",
      "structureType": "string",
      "systemType": "string | null",
      "sourcePageNumber": "number",
      "rimElevation": "number | null",
      "invertIn": "number | null",
      "invertOut": "number | null",
      "station": "string | null"
    }
  ]
}
```

### Field Definitions

| Field | Type | Description |
|-------|------|-------------|
| `projectId` | UUID | Auto-generated unique identifier |
| `sourceFile` | string | Input PDF filename |
| `pageNumber` | number | PDF page count |
| `structures` | array | List of extracted structures |

#### Structure Object Fields

| Field | Type | Description | Example |
|-------|------|-------------|---------|
| `structureId` | string | Structure identifier | "MH-1", "CB-3A" |
| `structureType` | string | Classification | "Manhole", "Catch Basin" |
| `systemType` | string/null | Drainage system type | "Storm", "Sanitary" |
| `sourcePageNumber` | number | Page where found | 1 |
| `rimElevation` | float/null | RIM/TOP elevation | 452.50 |
| `invertIn` | float/null | Inlet invert elevation | 448.20 |
| `invertOut` | float/null | Outlet invert elevation | 447.80 |
| `station` | string/null | Station reference | "12+50.00" |

### Example Output

```json
{
  "projectId": "4e287c55-964a-43fc-98a9-cdd325d1b81e",
  "sourceFile": "input.pdf",
  "pageNumber": 1,
  "structures": [
    {
      "structureId": "MH-1",
      "structureType": "Manhole",
      "systemType": "Storm",
      "sourcePageNumber": 1,
      "rimElevation": 452.50,
      "invertIn": 448.20,
      "invertOut": 447.80,
      "station": null
    },
    {
      "structureId": "CB-3",
      "structureType": "Catch Basin",
      "systemType": "Storm",
      "sourcePageNumber": 1,
      "rimElevation": 598.93,
      "invertIn": 593.70,
      "invertOut": 593.59,
      "station": null
    }
  ]
}
```

---

## Core Processing Logic

### 1. Structure ID Detection

The system uses regex patterns to identify structure IDs:

```
Pattern: \b(MH|CB|CI|JB|HW|FES|DMH|SMH|STMH|DI|YI)[\s\-\.#]*([A-Z]?\d+...)

Matches:
  MH-1      → "Manhole"
  CB-3      → "Catch Basin"
  JB-5      → "Junction Box"
  CI-4      → "Curb Inlet"
  HW-2      → "Headwall"
  FES-1     → "Flared End Section"
```

### 2. Elevation Extraction

Regex patterns for elevation values:

| Pattern | Example Match |
|---------|---------------|
| `RIM_ELEVATION` | RIM=452.50, RIM 451.25, TOP 448.75 |
| `INVERT_IN` | IE IN=448.20, INV(IN)=444.30 |
| `INVERT_OUT` | IE OUT=447.80, INV(OUT)=443.85 |
| `STATION` | STA 12+50.00, STATION 10+00.50 |

### 3. Proximity-Based Association

Text blocks within 200 PDF points are grouped together:

```
Block 1: "MH-1"         at (100, 100)
Block 2: "RIM=452.50"   at (110, 115)  ← within 200 pts
Block 3: "IE IN=448.20" at (125, 130)  ← within 200 pts

Combined context: "MH-1 RIM=452.50 IE IN=448.20"
```

### 4. OCR Error Correction

Common OCR mistakes are automatically corrected:

| OCR Error | Correction |
|-----------|------------|
| O, o | → 0 |
| l, I, \| | → 1 |
| S, s | → 5 |
| R, B | → 8 |
| ? | → 7 |

### 5. Deduplication

When the same structure is found multiple times, the most complete entry is kept:

```
Entry 1: {id: "MH-1", rim: 452.5, ie_in: null, ie_out: null}
Entry 2: {id: "MH-1", rim: 452.5, ie_in: 448.2, ie_out: 447.8}

Result: Keep Entry 2 (more fields populated)
```

---

## Key Functions

### phase1_structure_extractor.py

| Function | Purpose |
|----------|---------|
| `extract_structures_from_pdf()` | Main orchestration function |
| `extract_structures_from_blocks()` | Proximity-based extraction |
| `extract_structures_from_text()` | Line-by-line fallback |
| `extract_from_context()` | Parse elevations from context |
| `parse_elevation()` | Clean OCR and parse numbers |
| `detect_page_system_type()` | Detect Storm/Sanitary |
| `deduplicate_structures()` | Remove duplicates |

### Data Classes

```python
@dataclass
class TextBlock:
    text: str
    x0, y0, x1, y1: float  # Bounding box
    page_num: int

@dataclass
class Structure:
    structureId: str
    structureType: str
    systemType: Optional[str]
    sourcePageNumber: int
    rimElevation: Optional[float]
    invertIn: Optional[float]
    invertOut: Optional[float]
    station: Optional[str]
```

---

## Configuration

### Key Constants

```python
PROXIMITY_THRESHOLD = 200          # PDF points for spatial association
CONFIDENCE_THRESHOLD = 0.30-0.40   # OCR confidence filters
ELEVATION_RANGE = (10, 10000)      # Valid elevation bounds
ZOOM_LEVELS = 2.0 to 4.0           # PDF render magnification
```

---

## Testing

Run the test suite to verify extraction patterns:

```bash
python test_extractor.py
```

Tests cover:
- Structure ID pattern recognition (13 cases)
- RIM elevation extraction (8 cases)
- Invert IN/OUT patterns (12 cases)
- Station pattern matching (6 cases)
- System type detection (6 cases)
- OCR noise handling (4 cases)
- Full extraction pipeline
- JSON output schema validation

---

## File Structure

| File | Purpose | Lines |
|------|---------|-------|
| `phase1_structure_extractor.py` | Main multi-backend extractor | 774 |
| `extract_free.py` | EasyOCR-based (offline) | 290 |
| `extract_structures.py` | Claude Vision API | 141 |
| `extract.py` | Legacy PDF processor | 113 |
| `test_extractor.py` | Test suite | 349 |
| `debug_ocr.py` | OCR debugging tool | 34 |
| `debug_ocr_hires.py` | High-res OCR debug | 56 |

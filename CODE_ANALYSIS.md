# Code Analysis: How output.json Was Created

## Analysis: How `output.json` Was Created

### The Script That Created output.json

Based on the output structure and specific patterns, **`extract_free.py`** created your `output.json`. Here's the evidence:

| Evidence | Explanation |
|----------|-------------|
| `EXCB2`, `EXCB3` structure IDs | Lines 173-209 in `extract_free.py` have specific logic to create `EXCB` prefixes |
| `"Existing Catch Basin"` type | Line 202 in `extract_free.py` explicitly sets this type |
| `"Junction Box"` for `A1` | Line 141 in `extract_free.py`: `struct_type = 'Junction Box' if struct_id.startswith('A')` |
| Output format matches | Both have `projectId`, `sourceFile`, `pageNumber`, `structures` |

**`extract_free.py` uses EasyOCR locally - NO Claude API is used for this output.**

---

## Claude API Usage Summary

| File | Uses Claude API? | Model | What It Does |
|------|-----------------|-------|--------------|
| `extract_structures.py` | **YES** | `claude-sonnet-4-20250514` | Sends PDF image → Claude extracts ALL structures directly as JSON |
| `phase1_structure_extractor.py` | **Optional** | `claude-sonnet-4-20250514` | Only if `--backend claude` flag. Claude does OCR only, then local regex parsing |
| `extract.py` | **YES** | `claude-3-5-sonnet-20241022` | Legacy. Sends image → Claude extracts pipe data → Outputs PDF |
| `extract_free.py` | **NO** | N/A | Uses EasyOCR locally, no API calls |

---

## Code Status: What's Useful vs. Useless

### USELESS / REDUNDANT CODE

| File | Lines | Status | Reason |
|------|-------|--------|--------|
| `extract.py` | 113 | **DEPRECATED** | Uses old Claude model, outputs PDF not JSON, extracts pipes not structures |
| `debug_ocr.py` | 34 | **DEBUG ONLY** | Just prints OCR output for debugging |
| `debug_ocr_hires.py` | 56 | **DEBUG ONLY** | High-res OCR debugging |
| `test_extractor.py` | 349 | **TESTING** | Not production code |

### ACTIVE / USEFUL CODE

| File | Lines | Status | Use Case |
|------|-------|--------|----------|
| `extract_free.py` | 290 | **ACTIVE** | Created your output.json. Local EasyOCR, no API costs |
| `extract_structures.py` | 141 | **ALTERNATIVE** | Claude API extraction. Potentially more accurate but costs money |
| `phase1_structure_extractor.py` | 774 | **MOST COMPLETE** | Multi-backend, most features, but different output format |

---

## Your Current Workflow

```
input.pdf
    │
    ▼
┌─────────────────────────────────────────────────┐
│           extract_free.py (USED)                │
│                                                 │
│  1. PyMuPDF renders PDF at 4x zoom              │
│  2. EasyOCR extracts text with positions        │
│  3. Regex finds RIM, IE IN, IE OUT patterns     │
│  4. Proximity grouping (350pt) associates       │
│     structure IDs with their elevations         │
│  5. Outputs JSON                                │
│                                                 │
│  NO CLAUDE API CALLS                            │
└─────────────────────────────────────────────────┘
    │
    ▼
output.json
```

---

## Files You Can Delete

If you only need local extraction (no API):

```
DELETE:
├── extract.py           # Deprecated, wrong output format
├── debug_ocr.py         # Debug utility
├── debug_ocr_hires.py   # Debug utility
└── test_extractor.py    # Testing only

KEEP:
├── extract_free.py              # Your current working solution
├── extract_structures.py        # Claude API alternative (if you want to use it)
└── phase1_structure_extractor.py # Most complete (keep if you want flexibility)
```

---

## If You Want to Use Claude API

Your `extract_structures.py` has a **hardcoded API key** on line 12:
```python
API_KEY = "sk-ant-api03-XwaBa..."
```

This calls **Claude Sonnet 4** which:
1. Receives the PDF as a base64 image
2. Claude visually analyzes the drawing
3. Claude returns structured JSON directly

To use it instead:
```bash
python extract_structures.py
```

This would overwrite `output.json` with Claude's extraction (potentially different results).

---

## Output.json Contents (Current)

```json
{
  "projectId": "4e287c55-964a-43fc-98a9-cdd325d1b81e",
  "sourceFile": "input.pdf",
  "pageNumber": 1,
  "structures": [
    {
      "structureId": "A1",
      "structureType": "Junction Box",
      "systemType": "Storm",
      "sourcePageNumber": 1,
      "rimElevation": 601.17,
      "invertIn": 593.54,
      "invertOut": 593.54,
      "station": null
    },
    {
      "structureId": "CB3",
      "structureType": "Catch Basin",
      "systemType": "Storm",
      "sourcePageNumber": 1,
      "rimElevation": 598.93,
      "invertIn": 593.7,
      "invertOut": 593.59,
      "station": null
    },
    {
      "structureId": "EXCB2",
      "structureType": "Existing Catch Basin",
      "systemType": "Storm",
      "sourcePageNumber": 1,
      "rimElevation": 597.0,
      "invertIn": null,
      "invertOut": 593.0,
      "station": null
    },
    {
      "structureId": "EXCB3",
      "structureType": "Existing Catch Basin",
      "systemType": "Storm",
      "sourcePageNumber": 1,
      "rimElevation": 598.93,
      "invertIn": 593.7,
      "invertOut": 593.59,
      "station": null
    }
  ]
}
```

---

## Summary

| Question | Answer |
|----------|--------|
| Which script created output.json? | `extract_free.py` |
| Is Claude API being used? | **NO** - EasyOCR (local) is used |
| What model would be used if Claude API? | `claude-sonnet-4-20250514` (in extract_structures.py) |
| How many files are useless? | 4 files (extract.py, debug_ocr.py, debug_ocr_hires.py, test_extractor.py) |
| How many files are useful? | 3 files (extract_free.py, extract_structures.py, phase1_structure_extractor.py) |

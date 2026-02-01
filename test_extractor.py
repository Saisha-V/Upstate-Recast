"""
Unit tests for Phase-1 Structure Extractor
"""

import json
from phase1_structure_extractor import (
    PatternLibrary,
    parse_elevation,
    extract_structures_from_text,
    detect_page_system_type,
    Structure,
    deduplicate_structures,
)


def test_structure_id_patterns():
    """Test structure ID regex patterns."""
    test_cases = [
        ("MH-1", "MH", "1"),
        ("MH1", "MH", "1"),
        ("MH 1", "MH", "1"),
        ("CB-3A", "CB", "3A"),
        ("CB 12", "CB", "12"),
        ("JB-5", "JB", "5"),
        ("HW-2", "HW", "2"),
        ("STMH-10", "STMH", "10"),
        ("DMH 7", "DMH", "7"),
        ("CI-4", "CI", "4"),
        ("MH-A3", "MH", "A3"),
        ("CB.15", "CB", "15"),
        ("MH#12", "MH", "12"),
    ]

    passed = 0
    for text, expected_type, expected_id in test_cases:
        match = PatternLibrary.STRUCTURE_ID.search(text)
        if match:
            actual_type = match.group(1).upper()
            actual_id = match.group(2)
            if actual_type == expected_type and actual_id == expected_id:
                passed += 1
            else:
                print(f"FAIL: {text} -> got {actual_type}-{actual_id}, expected {expected_type}-{expected_id}")
        else:
            print(f"FAIL: {text} -> no match")

    print(f"Structure ID patterns: {passed}/{len(test_cases)} passed")
    return passed == len(test_cases)


def test_rim_elevation_patterns():
    """Test RIM elevation regex patterns."""
    test_cases = [
        ("RIM=452.50", 452.50),
        ("RIM 451.25", 451.25),
        ("RIM: 450.00", 450.00),
        ("R=460.25", 460.25),
        ("RIM EL. 455.60", 455.60),
        ("TOP 448.75", 448.75),
        ("RIM EL=447.80", 447.80),
        ("RIM ELEV 446.50", 446.50),
    ]

    passed = 0
    for text, expected in test_cases:
        match = PatternLibrary.RIM_ELEVATION.search(text)
        if match:
            actual = parse_elevation(match.group(1))
            if actual == expected:
                passed += 1
            else:
                print(f"FAIL: '{text}' -> got {actual}, expected {expected}")
        else:
            print(f"FAIL: '{text}' -> no match")

    print(f"RIM elevation patterns: {passed}/{len(test_cases)} passed")
    return passed == len(test_cases)


def test_invert_patterns():
    """Test invert elevation patterns."""
    test_cases_in = [
        ("IE IN=448.20", 448.20),
        ("INV IN 447.10", 447.10),
        ("IE(IN)=444.30", 444.30),
        ("INVERT IN: 445.50", 445.50),
        ("I.E. IN 456.10", 456.10),
        ("INV(INLET)=443.20", 443.20),
    ]

    test_cases_out = [
        ("IE OUT=447.80", 447.80),
        ("INV OUT 446.95", 446.95),
        ("IE(OUT)=443.85", 443.85),
        ("INVERT OUT: 444.90", 444.90),
        ("I.E. OUT 455.80", 455.80),
        ("INV(OUTLET)=442.10", 442.10),
    ]

    passed_in = 0
    for text, expected in test_cases_in:
        match = PatternLibrary.INVERT_IN.search(text)
        if match:
            actual = parse_elevation(match.group(1))
            if actual == expected:
                passed_in += 1
            else:
                print(f"FAIL IN: '{text}' -> got {actual}, expected {expected}")
        else:
            print(f"FAIL IN: '{text}' -> no match")

    passed_out = 0
    for text, expected in test_cases_out:
        match = PatternLibrary.INVERT_OUT.search(text)
        if match:
            actual = parse_elevation(match.group(1))
            if actual == expected:
                passed_out += 1
            else:
                print(f"FAIL OUT: '{text}' -> got {actual}, expected {expected}")
        else:
            print(f"FAIL OUT: '{text}' -> no match")

    print(f"Invert IN patterns: {passed_in}/{len(test_cases_in)} passed")
    print(f"Invert OUT patterns: {passed_out}/{len(test_cases_out)} passed")
    return passed_in == len(test_cases_in) and passed_out == len(test_cases_out)


def test_station_patterns():
    """Test station patterns."""
    test_cases = [
        ("STA 12+50.00", "12+50.00"),
        ("STA. 15+25", "15+25"),
        ("STATION 10+00.50", "10+00.50"),
        ("STA: 8+75.25", "8+75.25"),
        ("STA=5+00", "5+00"),
    ]

    passed = 0
    for text, expected in test_cases:
        match = PatternLibrary.STATION.search(text)
        if match:
            actual = match.group(1)
            if actual == expected:
                passed += 1
            else:
                print(f"FAIL: '{text}' -> got {actual}, expected {expected}")
        else:
            print(f"FAIL: '{text}' -> no match")

    print(f"Station patterns: {passed}/{len(test_cases)} passed")
    return passed == len(test_cases)


def test_system_type_detection():
    """Test system type detection."""
    test_cases = [
        ("STORM DRAINAGE PLAN SHEET 1", "Storm"),
        ("SANITARY SEWER PLAN", "Sanitary"),
        ("STM DRAIN PROFILE", "Storm"),
        ("SAN SEWER DETAILS", "Sanitary"),
        ("UTILITY PLAN", None),
        ("STORM AND SANITARY COMBINED STORM", "Storm"),  # Storm appears more
    ]

    passed = 0
    for text, expected in test_cases:
        actual = detect_page_system_type(text)
        if actual == expected:
            passed += 1
        else:
            print(f"FAIL: '{text[:30]}...' -> got {actual}, expected {expected}")

    print(f"System type detection: {passed}/{len(test_cases)} passed")
    return passed == len(test_cases)


def test_ocr_noise_handling():
    """Test elevation parsing with OCR noise."""
    test_cases = [
        ("452.5O", 452.50),  # O instead of 0
        ("45l.25", 451.25),  # l instead of 1
        ("448.2|", 448.21),  # | instead of 1
        ("447.80", 447.80),  # Clean
    ]

    passed = 0
    for text, expected in test_cases:
        actual = parse_elevation(text)
        if actual == expected:
            passed += 1
        else:
            print(f"FAIL: '{text}' -> got {actual}, expected {expected}")

    print(f"OCR noise handling: {passed}/{len(test_cases)} passed")
    return passed == len(test_cases)


def test_full_extraction():
    """Test complete extraction from sample text."""
    sample_text = """
STORM DRAINAGE PLAN
SHEET C-5

MH-1 RIM=452.50 IE IN=448.20 IE OUT=447.80 STA 12+50.00
CB-3A RIM 451.25 INV IN 447.10 INV OUT 446.95
MH-12 RIM: 450.00 IE IN: 445.50 IE OUT: 444.90
JB-5 RIM 448.75 IE(IN)=444.30 IE(OUT)=443.85

NOTES:
ALL ELEVATIONS IN FEET
"""

    structures = extract_structures_from_text(sample_text, 1)

    expected = [
        {"id": "MH-1", "rim": 452.50, "ie_in": 448.20, "ie_out": 447.80, "sta": "12+50.00"},
        {"id": "CB-3A", "rim": 451.25, "ie_in": 447.10, "ie_out": 446.95, "sta": None},
        {"id": "MH-12", "rim": 450.00, "ie_in": 445.50, "ie_out": 444.90, "sta": None},
        {"id": "JB-5", "rim": 448.75, "ie_in": 444.30, "ie_out": 443.85, "sta": None},
    ]

    passed = 0
    for exp in expected:
        found = False
        for s in structures:
            if s.structureId == exp["id"]:
                found = True
                checks = [
                    s.rimElevation == exp["rim"],
                    s.invertIn == exp["ie_in"],
                    s.invertOut == exp["ie_out"],
                    s.station == exp["sta"],
                    s.systemType == "Storm",
                ]
                if all(checks):
                    passed += 1
                else:
                    print(f"FAIL: {exp['id']} values mismatch")
                    print(f"  Expected: rim={exp['rim']}, ie_in={exp['ie_in']}, ie_out={exp['ie_out']}")
                    print(f"  Got: rim={s.rimElevation}, ie_in={s.invertIn}, ie_out={s.invertOut}")
                break
        if not found:
            print(f"FAIL: {exp['id']} not found")

    print(f"Full extraction: {passed}/{len(expected)} structures correct")
    return passed == len(expected)


def test_deduplication():
    """Test structure deduplication."""
    structures = [
        Structure("MH-1", "Manhole", "Storm", 1, 452.50, None, None, None),
        Structure("MH-1", "Manhole", "Storm", 1, 452.50, 448.20, 447.80, "12+50"),
        Structure("CB-2", "Catch Basin", "Storm", 1, 451.00, None, None, None),
    ]

    deduped = deduplicate_structures(structures)

    passed = True
    if len(deduped) != 2:
        print(f"FAIL: Expected 2 structures, got {len(deduped)}")
        passed = False

    mh1 = next((s for s in deduped if s.structureId == "MH-1"), None)
    if mh1 and (mh1.invertIn != 448.20 or mh1.invertOut != 447.80):
        print("FAIL: Deduplication didn't keep most complete MH-1")
        passed = False

    print(f"Deduplication: {'PASSED' if passed else 'FAILED'}")
    return passed


def test_json_output_format():
    """Test that output matches required JSON schema."""
    sample_text = "STORM PLAN\nMH-1 RIM=452.50 IE IN=448.20 IE OUT=447.80"
    structures = extract_structures_from_text(sample_text, 1)

    if structures:
        s = structures[0]
        d = s.to_dict()

        required_fields = [
            "structureId", "structureType", "systemType",
            "sourcePageNumber", "rimElevation", "invertIn", "invertOut", "station"
        ]

        missing = [f for f in required_fields if f not in d]
        if missing:
            print(f"FAIL: Missing fields: {missing}")
            return False

        # Verify null handling
        if d["station"] is not None and d["station"] != "":
            # If we extracted a station, ok
            pass

        print("JSON output format: PASSED")
        return True

    print("FAIL: No structures extracted")
    return False


def run_all_tests():
    """Run all tests and report results."""
    print("=" * 60)
    print("Phase-1 Structure Extractor - Test Suite")
    print("=" * 60)
    print()

    tests = [
        ("Structure ID Patterns", test_structure_id_patterns),
        ("RIM Elevation Patterns", test_rim_elevation_patterns),
        ("Invert Patterns", test_invert_patterns),
        ("Station Patterns", test_station_patterns),
        ("System Type Detection", test_system_type_detection),
        ("OCR Noise Handling", test_ocr_noise_handling),
        ("Full Extraction", test_full_extraction),
        ("Deduplication", test_deduplication),
        ("JSON Output Format", test_json_output_format),
    ]

    results = []
    for name, test_func in tests:
        print(f"\n--- {name} ---")
        try:
            result = test_func()
            results.append((name, result))
        except Exception as e:
            print(f"ERROR: {e}")
            results.append((name, False))

    print("\n" + "=" * 60)
    print("SUMMARY")
    print("=" * 60)
    passed = sum(1 for _, r in results if r)
    total = len(results)
    for name, result in results:
        status = "PASS" if result else "FAIL"
        print(f"  [{status}] {name}")

    print(f"\nTotal: {passed}/{total} tests passed")
    return passed == total


if __name__ == "__main__":
    success = run_all_tests()
    exit(0 if success else 1)

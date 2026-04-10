import json
import sys
from pathlib import Path

SCHEMAS_DIR = Path(__file__).parent.parent / "src" / "uds" / "schemas"

REQUIRED_SCHEMAS = {
    "prd_v1.json": ["PRD", "document_type", "metadata", "requirements"],
    "tdd_v1.json": ["TDD", "document_type", "metadata", "architecture"],
    "tcd_v1.json": ["TCD", "document_type", "metadata", "test_suites"],
}


def validate_schemas() -> bool:
    all_passed = True

    for schema_file, required_keys in REQUIRED_SCHEMAS.items():
        schema_path = SCHEMAS_DIR / schema_file
        print(f"\nValidating {schema_file}...")

        if not schema_path.exists():
            print(f"  FAIL: Schema file not found: {schema_path}")
            all_passed = False
            continue

        try:
            content = schema_path.read_text(encoding="utf-8")
            schema = json.loads(content)
        except json.JSONDecodeError as e:
            print(f"  FAIL: Invalid JSON: {e}")
            all_passed = False
            continue

        for key in required_keys:
            if key == "PRD" or key == "TDD" or key == "TCD":
                const_val = schema.get("properties", {}).get("document_type", {}).get("const")
                if const_val != key:
                    print(f"  FAIL: document_type const should be '{key}', got '{const_val}'")
                    all_passed = False
                else:
                    print(f"  PASS: document_type const = '{key}'")
            elif key in schema.get("properties", {}):
                print(f"  PASS: Has '{key}' property")
            elif key in schema.get("required", []):
                print(f"  PASS: '{key}' is required")
            else:
                print(f"  WARN: '{key}' not found as top-level property")

        if "$schema" not in schema:
            print(f"  WARN: No $schema specified")
        else:
            print(f"  PASS: Has $schema")

        if "title" not in schema:
            print(f"  WARN: No title specified")
        else:
            print(f"  PASS: Has title: {schema['title']}")

    return all_passed


def main() -> int:
    print("=" * 60)
    print("UDS Schema Validation")
    print("=" * 60)

    passed = validate_schemas()

    print("\n" + "=" * 60)
    if passed:
        print("ALL SCHEMAS VALID")
        return 0
    else:
        print("SOME SCHEMAS FAILED")
        return 1


if __name__ == "__main__":
    sys.exit(main())

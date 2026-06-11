"""
Validates input (raw: Schema A) and output (clean: Schema B) schemas used by P3 preprocessing.

Run from root repo (run for raw and clean JSONL files - 1000 samples, random 1000 samples, random 10K samples):
  python docs/validate_schemas.py --schema raw --file docs/testdata/sample_raw_1000.jsonl
  python docs/validate_schemas.py --schema clean --file docs/sample_clean_1000.jsonl
"""

# importing required libraries 
import argparse
import json

# required fields and data types for each schema in CONTRACTS.md
REQUIRED_FIELDS = {
    "raw": {
        "id": str,
        "author": str,
        "created_utc": int,
        "body": str,
        "score": int,
        "subreddit": str,
        "controversiality": int,
    },
    "clean": {
        "id": str,
        "created_utc": int,
        "subreddit": str,
        "language": str,
        "tokens": list,
        "original_body": str,
    },
}

# checking one message with its selected schema and returning all validation errors
def validate(schema_name: str, message: dict) -> list[str]:
    errors = []
    fields = REQUIRED_FIELDS[schema_name]

    # checking if every required field exists and has expected data type
    for field, expected_type in fields.items():
        if field not in message:
            errors.append(f"MISSING field: {field}")
        elif not isinstance(message[field], expected_type):
            errors.append(
                f"WRONG TYPE: {field} should be {expected_type.__name__}, "
                f"got {type(message[field]).__name__}"
            )
    # reject fields that are not included in selected schema
    allowed = set(fields)
    extra = set(message) - allowed

    if extra:
        errors.append(f"EXTRA fields not in schema: {sorted(extra)}")

    # every value inside the tokens list in schema B needs to be a string
    if schema_name == "clean":
        if not all(isinstance(t, str) for t in message.get("tokens", [])):
            errors.append("tokens must contain only strings")

    # empty list means that message passed validation
    return errors

# reading command-line arguments, loading messages, and displaying validation results
def main():
    # defining supported command-line options
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--schema",
        choices=["raw", "clean"],
        required=True,
    )
    parser.add_argument("--message", type=str)
    parser.add_argument("--file", type=str, help="JSONL file to validate")
    args = parser.parse_args()

    # user must provide either one JSON message or JSONL file
    if not args.message and not args.file:
        parser.error("provide --message or --file")

    # storing each message together with its line number for useful error reporting
    messages = []

    # parsing one JSON message supplied directly through command line
    if args.message:
        messages.append((1, json.loads(args.message)))

    # reading non-empty JSONL lines from the selected file
    if args.file:
        with open(args.file, encoding="utf-8") as f:
            for line_no, line in enumerate(f, 1):
                if line.strip():
                    messages.append((line_no, json.loads(line)))

    # validating every loaded message and printing any errors found
    failed = False

    for line_no, msg in messages:
        errs = validate(args.schema, msg)

        if errs:
            failed = True
            print(f"VALIDATION FAILED line {line_no}:")

            for e in errs:
                print(f"  - {e}")

    # printing success message only when every message passes validation
    if not failed:
        print(f"OK - {len(messages)} message(s) valid.")

# running main() only when this script is executed directly
if __name__ == "__main__":
    main()
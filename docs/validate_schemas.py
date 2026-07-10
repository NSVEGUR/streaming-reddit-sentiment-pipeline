"""
Small schema checker for the four message types used in this project. Validates either a single JSON message or a JSONL file of messages.

Run from root repo:
  python docs/validate_schemas.py --schema raw --file docs/testdata/sample_raw_1000.jsonl
  python docs/validate_schemas.py --schema clean --file docs/sample_clean_1000.jsonl
  python docs/validate_schemas.py --schema results --message '<json>'
"""

# importing required modules
import argparse
import json

# required fields and their expected types for each schema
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
    "results": {
        "keyword": str,
        "window_start_utc": int,
        "window_end_utc": int,
        "positive_count": int,
        "negative_count": int,
        "total_count": int,
        "positive_pct": float,
        "negative_pct": float,
        "model_version": str,
    },
    "keywords": {
        "keywords": list,
        "requested_at_utc": int,
    },
}

# optional fields are allowed but only with these types
OPTIONAL_FIELDS = {
    "raw": {},
    "clean": {},
    "results": {
        "subreddit": (str, type(None)),
        "original_body": (str, type(None)),
        "created_utc": (int, type(None)),
    },
    "keywords": {},
}

# validate a single message against the selected schema and return list of error messages if any
def validate(schema_name: str, message: dict) -> list[str]:
    # collect all schema problems for this message
    errors = []
    fields = REQUIRED_FIELDS[schema_name]

    # check if required fields exist and have the correct types
    for field, expected_type in fields.items():
        if field not in message:
            errors.append(f"MISSING field: {field}")
        elif not isinstance(message[field], expected_type):
            errors.append(
                f"WRONG TYPE: {field} should be {expected_type.__name__}, "
                f"got {type(message[field]).__name__}"
            )

    # check optional fields only when they are present
    optional = OPTIONAL_FIELDS[schema_name]
    for field, expected_type in optional.items():
        if field in message and not isinstance(message[field], expected_type):
            names = " or ".join(t.__name__ for t in expected_type)
            errors.append(
                f"WRONG TYPE: {field} should be {names}, "
                f"got {type(message[field]).__name__}"
            )

    # reject fields that are not part of the selected schema
    allowed = set(fields) | set(optional)
    extra = set(message) - allowed
    if extra:
        errors.append(f"EXTRA fields not in schema: {sorted(extra)}")

    # clean comments must have string tokens only 
    if schema_name == "clean":
        if not all(isinstance(t, str) for t in message.get("tokens", [])):
            errors.append("tokens must contain only strings")

    # results messages need extra consistency checks
    if schema_name == "results":
        expected_total = message.get("positive_count", 0) + message.get(
            "negative_count", 0
        )
        if message.get("total_count") != expected_total:
            errors.append("total_count must equal positive_count + negative_count")
        total = message.get("positive_pct", 0) + message.get("negative_pct", 0)
        if abs(total - 100.0) > 0.1:
            errors.append(f"positive_pct + negative_pct = {total}, expected 100.0")
        if message.get("window_end_utc", 0) <= message.get("window_start_utc", 0):
            errors.append("window_end_utc must be greater than window_start_utc")

    # keyword requests must contain valid keyword list
    if schema_name == "keywords":
        keywords = message.get("keywords", [])
        if not (1 <= len(keywords) <= 10):
            errors.append("keywords must contain 1 to 10 values")
        if not all(isinstance(k, str) and k.strip() for k in keywords):
            errors.append("keywords must be non-empty strings")

    return errors

# parse CLI arguments and validate either one message or a JSONL file of messages
def main():
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--schema",
        choices=["raw", "clean", "results", "keywords"],
        required=True,
    )
    parser.add_argument("--message", type=str)
    parser.add_argument("--file", type=str, help="JSONL file to validate")
    args = parser.parse_args()

    # require atleast one input source
    if not args.message and not args.file:
        parser.error("provide --message or --file")

    # load messages from CLI JSON or JSONL file 
    messages = []
    if args.message:
        messages.append((1, json.loads(args.message)))
    if args.file:
        with open(args.file, encoding="utf-8") as f:
            for line_no, line in enumerate(f, 1):
                if line.strip():
                    messages.append((line_no, json.loads(line)))

    # validate every loaded message and print all errors
    failed = False
    for line_no, msg in messages:
        errs = validate(args.schema, msg)
        if errs:
            failed = True
            print(f"VALIDATION FAILED line {line_no}:")
            for e in errs:
                print(f"  - {e}")

    # print success only if no message failed validation 
    if not failed:
        print(f"OK - {len(messages)} message(s) valid.")

# run validator when called from command line
if __name__ == "__main__":
    main()

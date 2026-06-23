# Offline JSONL runner for P3 preprocessing
# This script applies the same cleaner used by Flink to local raw sample files

import argparse
import json
from pathlib import Path

from cleaner import preprocess_comment

# Read a raw JSONL file line by line, clean each comment, and write Schema B JSONL
def generate_clean_sample(input_path, output_path):
    processed = 0
    errors = []

    with input_path.open("r", encoding="utf-8") as input_file, output_path.open(
        "w", encoding="utf-8"
    ) as output_file:
        for line_number, line in enumerate(input_file, 1):
            if not line.strip():
                continue

            try:
                # Each JSONL line represents one raw Reddit comment, equivalent to one Kafka message value.
                raw = json.loads(line)
                # Convert one Schema A comment into one Schema B comment
                clean = preprocess_comment(raw)
                # Keep ensure_ascii=False so emojis remain readable in the output JSONL
                output_file.write(json.dumps(clean, ensure_ascii=False) + "\n")
                processed += 1
            except Exception as exc:
                errors.append((line_number, str(exc)))

    return processed, errors

# Load few cleaned records for terminal preview
def preview_file(path, limit=3):
    previews = []

    with path.open("r", encoding="utf-8") as file:
        for line in file:
            if line.strip():
                previews.append(json.loads(line))
            if len(previews) == limit:
                break

    return previews

# Command-line entry point for choosing input/output files and preview size
def main():
    parser = argparse.ArgumentParser(
        description="Generate P3 Schema B clean sample from P1 Schema A raw JSONL."
    )
    parser.add_argument(
        "--input",
        default="docs/testdata/sample_raw_1000.jsonl",
        help="Path to raw Schema A JSONL file.",
    )
    parser.add_argument(
        "--output",
        default="docs/sample_clean_1000.jsonl",
        help="Path where clean Schema B JSONL should be written.",
    )
    parser.add_argument(
        "--preview",
        type=int,
        default=3,
        help="Number of clean records to print after generation.",
    )
    args = parser.parse_args()

    input_path = Path(args.input)
    output_path = Path(args.output)
    output_path.parent.mkdir(parents=True, exist_ok=True)

    processed, errors = generate_clean_sample(input_path, output_path)
    
    # Print a compact run summary for demos and quick validation.
    print("=" * 72)
    print("P3 clean sample generation")
    print(f"Input:  {input_path}")
    print(f"Output: {output_path}")
    print(f"Records processed: {processed}")
    print(f"Errors: {len(errors)}")

    if errors:
        print("First errors:")
        for line_number, error in errors[:5]:
            print(f"  line {line_number}: {error}")

    print("=" * 72)
    print(f"Preview: first {args.preview} clean records")

    for index, record in enumerate(preview_file(output_path, args.preview), 1):
        print("-" * 72)
        print(f"Record {index}")
        print(json.dumps(record, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()

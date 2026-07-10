"""
Generate clean Schema B JSONL files from raw Schema A JSONL samples.

This is an offline helper for reproducing the committed sample files in
'docs/'. It uses the same 'preprocess_comment()' wrapper as the streaming
Flink job, so records dropped by the current cleaner policy are skipped here
instead of being written as JSON 'null'.
"""
# Standard libraries for CLI arguments, JSONL reading, and file paths
import argparse
import json
from pathlib import Path

# Use the same cleaner wrapper used for local testing
from cleaner import preprocess_comment

# Convert one raw JSONL file into one clean JSONL file
def generate_clean_sample(input_path: Path, output_path: Path) -> dict:
    # Clean one raw JSONL file and return a compact run summary
    # Track how many records were read, written, dropped, or failed
    summary = {
        "raw_records": 0,
        "clean_records": 0,
        "dropped_records": 0,
        "errors": [],
    }

    # Create the output folder if it does not exist
    output_path.parent.mkdir(parents=True, exist_ok=True)

    # Read raw records line by line and write clean records as JSONL
    with input_path.open("r", encoding="utf-8") as input_file, output_path.open(
        "w", encoding="utf-8", newline="\n"
    ) as output_file:
        for line_number, line in enumerate(input_file, 1):
            # Skip blank lines in the input file
            line = line.strip()
            if not line:
                continue
            # Count only non-empty raw records
            summary["raw_records"] += 1

            # Parse and clean one raw comment
            try:
                clean = preprocess_comment(json.loads(line))
            
            # Keep going even if one line is malformed 
            except Exception as exc:
                summary["errors"].append((line_number, str(exc)))
                continue

            # Dropped records are not written as null
            if clean is None:
                summary["dropped_records"] += 1
                continue

            # Write one valid clean Schema B record
            output_file.write(json.dumps(clean, ensure_ascii=False) + "\n")
            summary["clean_records"] += 1

    # Return counts for the terminal summary
    return summary

# Read a few generated records for quick inspection
def preview_file(path: Path, limit: int) -> list[dict]:
    """Load a small preview from the generated JSONL output."""
    
    # No preview needed when limit is zero
    if limit <= 0:
        return []

    # Collect the first non-empty JSONL records
    preview = []
    with path.open("r", encoding="utf-8") as file:
        for line in file:
            if line.strip():
                preview.append(json.loads(line))
            if len(preview) == limit:
                break

    return preview

# Parse command-line arguments and run generation
def main() -> None:
    # CLI options choose input, output, and preview size
    parser = argparse.ArgumentParser(
        description="Generate clean Schema B JSONL from raw Reddit Schema A JSONL."
    )
    parser.add_argument(
        "--input",
        default="docs/testdata/sample_raw_1000.jsonl",
        help="Path to the raw Schema A JSONL input file.",
    )
    parser.add_argument(
        "--output",
        default="docs/sample_clean_1000.jsonl",
        help="Path where the clean Schema B JSONL file should be written.",
    )
    parser.add_argument(
        "--preview",
        type=int,
        default=3,
        help="Number of generated records to print after generation.",
    )
    args = parser.parse_args()

    # Convert CLI path strings into Path objects
    input_path = Path(args.input)
    output_path = Path(args.output)

    # Generate the clean file and collect run statistics
    summary = generate_clean_sample(input_path, output_path)

    # Print a compact summary of the generation run
    print("=" * 72)
    print("Clean sample generation")
    print(f"Input:           {input_path}")
    print(f"Output:          {output_path}")
    print(f"Raw records:     {summary['raw_records']}")
    print(f"Clean records:   {summary['clean_records']}")
    print(f"Dropped records: {summary['dropped_records']}")
    print(f"Errors:          {len(summary['errors'])}")

    # Print a compact summary of the generation run
    if summary["errors"]:
        # Show a few errors without flooding the terminal
        print("First errors:")
        for line_number, error in summary["errors"][:5]:
            print(f"  line {line_number}: {error}")

    if args.preview > 0:
        print("=" * 72)
        # Print sample output records if requested
        print(f"Preview: first {args.preview} clean records")
        for index, record in enumerate(preview_file(output_path, args.preview), 1):
            print("-" * 72)
            print(f"Record {index}")
            print(json.dumps(record, ensure_ascii=False, indent=2))

# Run the script when called directly
if __name__ == "__main__":
    main()

import json
from Provide_Data import stream_reddit_comments, filter_comment
import os

try:
    os.makedirs("docs", exist_ok=True)
except OSError as e:
    print(f"Could not create path: {e}")
    raise
# Run this script once to generate the sample file for P3
with open("docs/sample_raw_1000.jsonl", "w", encoding="utf-8") as out:
    count = 0
    for raw in stream_reddit_comments("../data/RC_2019-04.zst"):
        comment = filter_comment(raw)
        if comment:
            out.write(json.dumps(comment, ensure_ascii=False) + "\n")
            count += 1
            if count >= 1000:
                break
print("Sample file written.")

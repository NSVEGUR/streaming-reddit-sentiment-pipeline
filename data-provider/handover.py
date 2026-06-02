import json
from Provide_Data import stream_reddit_comments, filter_comment
import os
import random

try:
    os.makedirs("docs", exist_ok=True)
except OSError as e:
    print(f"Could not create path: {e}")
    raise
# Run this script once to generate the sample file for P3
#run now to create 50k comments

sample_size = 1000
reservoir = []

for i, raw in enumerate(stream_reddit_comments("../data/RC_2019-04.zst")):
    comment = filter_comment(raw)

    if not comment:
        continue

    if len(reservoir) < sample_size:
        reservoir.append(comment)

    else:
        j = random.randint(0, i)
        if j < sample_size:
            reservoir[j] = comment

with open("docs/sample_raw_random_1K.jsonl", "w", encoding="utf-8") as out:
    for comment in reservoir:
        out.write(json.dumps(comment, ensure_ascii=False) + "\n")
print("Sample file written.")

"""TEMPORARY (#1021 E3, removed before ready): summarise a paired recording made with tools/starts/paired.py."""
import collections
import json
from pathlib import Path
import sys

folder = Path(sys.argv[1])
entries = []
for path in sorted(folder.glob("*.jsonl")):
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            entries.append(json.loads(line))

compared = collections.Counter()
same = collections.Counter()
unpaired = collections.Counter()
differing, unexplained = [], []
for entry in entries:
    kind = entry["kind"]
    pair = entry.get("pair")
    if pair is None:
        unpaired[kind] += 1
        continue
    compared[kind] += 1
    explained = pair["lines"] == pair["files"] - len(pair["unexited"])
    if pair["trace2"] == pair["performance"]:
        same[kind] += 1
        if not explained:
            unexplained.append(entry)
    else:
        differing.append(entry)
        if not explained:
            unexplained.append(entry)

print(f"lines read: {len(entries)}")
for kind in sorted(compared):
    print(f"{kind}: compared {compared[kind]}, same figure both ways {same[kind]},"
          f" differing {compared[kind] - same[kind]}")
print(f"unpaired lines (a child pytest's own recording): {dict(unpaired)}")
print(f"summed trace2 figure {sum(e['pair']['trace2'] for e in entries if 'pair' in e)},"
      f" summed performance figure {sum(e['pair']['performance'] for e in entries if 'pair' in e)}")
print(f"\ndiffering windows: {len(differing)}")
for entry in differing:
    pair = entry["pair"]
    print(f"- {entry['kind']} {entry['id']}: trace2 {pair['trace2']}, performance {pair['performance']};"
          f" files {pair['files']}, lines {pair['lines']}, own gits {pair['direct']};"
          f" not exited normally: {json.dumps(pair['unexited'])}")
print(f"\nwindows the unexited gits do not explain: {len(unexplained)}")
for entry in unexplained:
    print(json.dumps(entry))

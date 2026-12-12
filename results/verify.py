"""Recompute the Colab turn-level metrics from the saved responses."""
import hashlib
import json
import re
from pathlib import Path

results = Path(__file__).resolve().parent
dataset = results.parent / 'dataset'
metrics = json.loads((results / 'metrics.json').read_text(encoding='utf-8'))
test = (dataset / 'test.jsonl').read_bytes()
assert hashlib.sha256(test).hexdigest() == metrics['test_sha256']
expected = []
for line in test.splitlines():
    row = json.loads(line)
    for message in row['messages']:
        if message['role'] == 'assistant':
            expected.append((row['group'], message))


def grade(message, text):
    calls = message.get('tool_calls')
    if not calls:
        return bool(text) and '<tool_call>' not in text and '"arguments"' not in text
    hits = re.findall(r'<tool_call>(.*?)</tool_call>', text, re.S)
    try:
        return len(hits) == 1 and json.loads(hits[0]) == calls[0]['function']
    except ValueError:
        return False


for model in ('base', 'expanded'):
    logs = (results / (model + '.jsonl')).read_text(encoding='utf-8').splitlines()
    assert len(logs) == len(expected)
    scores = {name: [0, 0] for name in ('tool_exact', 'no_tool_format', 'nonempty_response')}
    for line, (group, message) in zip(logs, expected):
        record = json.loads(line)
        assert record['group'] == group and record['expected'] == message
        text = record['generated'].strip()
        correct = grade(message, text)
        assert correct == record['correct'], group
        key = 'tool_exact' if message.get('tool_calls') else 'no_tool_format'
        scores[key][0] += int(correct)
        scores[key][1] += 1
        scores['nonempty_response'][0] += int(bool(text))
        scores['nonempty_response'][1] += 1
    assert scores == metrics[model], scores
    print(model, scores)

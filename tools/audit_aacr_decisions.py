"""Read one tree of unpacked AACR runs. Print JSON only, never scores or response text."""
import argparse
from collections import Counter
import json
import os
from pathlib import Path
import re
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'backend/src'))
from suites.aacr.decision import parse, VERSION

FILES = {'run-config.json', 'score-config.json', 'judge-requests.json', 'judge-audit.json',
         'evaluation-config.json', 'evaluation-scope.json'}
NORMAL = {'yes', 'no'}


def inherited(text):
    text = text.strip().lower()
    hit = any(word in text for word in ('yes', 'similar', 'same', 'identical', 'equivalent'))
    return hit and ('yes' not in text or 'no' not in text.split('yes')[0])


def classify(text):
    strict = parse(text)
    if strict:
        return strict
    # Triage only. Never use these patterns as production decisions.
    value = text.strip().lower()
    tokens = set(re.findall(r'\b(?:yes|no)\b', value))
    if len(tokens) == 2 or re.search(r'\b(?:but|however|maybe|possibly|uncertain)\b|\?', value):
        return 'ambiguous'
    if ('yes' in tokens and re.search(r'\b(?:not|different|unrelated)\b', value)
            or re.fullmatch(r'no[,.:! ]+(?:they are )?(?:the )?(?:same|similar|identical|equivalent)[.!]?', value)):
        return 'ambiguous'
    if re.fullmatch(r'(?:no[,.:! ]+)?(?:(?:they|these|the (?:two )?comments) are )?(?:not (?:the )?'
                    r'(?:same|similar|identical|equivalent)|different)(?: issues?| concerns?)?[.!]?', value):
        return 'suspected_false_hit' if inherited(value) else 'noncanonical_no'
    if re.fullmatch(r'(?:true|affirmative|match|agreed|是|一致)[.!。]?', value):
        return 'suspected_false_miss'
    return 'unparsed'


def read(folder, name):
    path = folder / name
    if path.is_symlink():
        raise ValueError('symlink')
    if not path.exists():
        return None
    return json.loads(path.read_text(encoding='utf-8-sig'))


def legacy_batch(folder, config, audit, scoring):
    suite = config.get('suite', {})
    name = suite.get('id') if isinstance(suite, dict) else suite
    evaluator = config.get('evaluator') or {}
    if isinstance(evaluator, str):
        evaluator = {'id': evaluator}
    if (name or scoring.get('suite_id') or 'aacr') != 'aacr' or evaluator.get('id', 'original') != 'original':
        return False
    if audit.get('decision_version') or scoring.get('decision_version'):
        return False
    if isinstance(suite, dict) and suite.get('parameters', {}).get('original_decision'):
        return False
    return (name == 'aacr' or scoring.get('suite_id') == 'aacr' or
            any((folder / f).is_file() for f in ('judge-audit.json', 'judge-requests.json',
                                                 'metrics/metrics_ocr_average.json')))


def observations(rows):
    comparison = Counter()
    counts = Counter()
    details = []
    for index, row in enumerate(rows):
        if row.get('decision_version'):
            raise ValueError('versioned or mixed records')
        if row.get('status') in ('failed', 'running'):
            counts['failed_or_running'] += 1
            continue
        text = row.get('answer')
        if row.get('status') != 'success' or not isinstance(text, str) or not text.strip():
            counts['unknown_record'] += 1
            continue
        category = classify(text)
        counts[category] += 1
        comparison[('hit' if inherited(text) else 'miss') + '->' + (parse(text) or 'invalid')] += 1
        if category not in NORMAL:
            case = row.get('instance_id') or row.get('case_id')
            details.append(dict(index=index, round=row.get('round'), request_no=row.get('request_no'),
                                category=category, old_hit=inherited(text), strict=parse(text),
                                case_id=case if isinstance(case, str) else None))
    return counts, details, comparison


def inspect(folder, source):
    config = read(folder, 'score-config.json') or read(folder, 'run-config.json') or {}
    audit = read(folder, 'judge-audit.json') or {}
    scoring = read(folder, 'evaluation-config.json') or {}
    if not legacy_batch(folder, config, audit, scoring):
        return None
    if config.get('simulation') or audit.get('mock') or 'playwright' in folder.parts:
        source = 'synthetic'
    return analyze_requests(folder, source, audit)


def analyze_requests(folder, source, audit):
    primary = read(folder, 'judge-requests.json')
    copy = audit.get('requests')
    rows = primary if primary is not None else copy
    if not isinstance(rows, list) or not all(isinstance(r, dict) for r in rows):
        return dict(source=source, state='unverifiable', reason='missing_or_invalid_requests')
    counts, details, comparison = observations(rows)
    scope = (read(folder, 'evaluation-scope.json') or {}).get('included', [])
    if not isinstance(scope, list) or not all(isinstance(item, str) for item in scope):
        scope = []
    return batch_summary(source, primary, rows, audit, counts, details, comparison, scope)


def batch_summary(source, primary, rows, audit, counts, details, comparison, scope):
    copy = audit.get('requests')
    consistent = copy is None or copy == rows
    complete = (audit.get('status') == 'complete' and consistent and not counts['unknown_record']
                and not any(r.get('status') == 'running' for r in rows)
                and any(r.get('status') == 'success' for r in rows))
    unresolved = sum(not row['case_id'] for row in details)
    state = 'flagged' if details else 'no_anomaly_observed' if complete else 'unverifiable'
    return dict(source=source, state=state, requests=len(rows), categories=dict(counts),
                audit_complete=audit.get('status') == 'complete', consistent=consistent,
                source_file='judge-requests.json' if primary is not None else 'judge-audit.json',
                comparison=dict(comparison), unlinked_anomalies=unresolved,
                possible_cases=scope if unresolved else [], anomalies=details)


def summarize(batches):
    counts = Counter()
    cases = set()
    comparison = Counter()
    for batch in batches:
        counts.update(batch.get('categories', {}))
        comparison.update(batch.get('comparison', {}))
        cases.update((batch['batch'], r['case_id']) for r in batch.get('anomalies', []) if r['case_id'])
    checked = sum(counts.values()) - counts['failed_or_running'] - counts['unknown_record']
    return dict(batches=len(batches), states=dict(Counter(b['state'] for b in batches)),
                requests=sum(counts.values()), checkable_responses=checked, categories=dict(counts),
                comparison=dict(comparison), unlinked_anomalies=sum(b.get('unlinked_anomalies', 0) for b in batches),
                anomalies=checked-counts['yes']-counts['no'], directly_linked_batch_cases=len(cases),
                checkable_batches=sum(bool(b.get('anomalies') or NORMAL.intersection(b.get('categories', {})))
                                      for b in batches))


def scan(root, source):
    batches = []
    errors = []
    for path, dirs, files in os.walk(root, onerror=lambda e: errors.append(e.filename)):
        dirs.sort()
        if not FILES.intersection(files):
            continue
        folder = Path(path)
        try:
            batch = inspect(folder, source)
        except (OSError, ValueError, TypeError, AttributeError):
            batch = dict(source='unknown', state='unverifiable', reason='read_or_schema_error')
        if batch:
            batches.append(dict(batch=str(folder.relative_to(root)), **batch))
    groups = {s: summarize([b for b in batches if b['source'] == s]) for s in ('real', 'synthetic', 'unknown')}
    return dict(candidate=VERSION, totals=groups, batches=batches, unreadable_directories=errors)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('root', type=Path)
    parser.add_argument('--source', choices=['real', 'synthetic', 'unknown'], default='unknown')
    args = parser.parse_args()
    if not args.root.is_dir() or args.root.is_symlink():
        parser.error('expected a directory of unpacked batches')
    result = scan(args.root, args.source)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return int(bool(result['unreadable_directories']))


if __name__ == '__main__':
    sys.exit(main())

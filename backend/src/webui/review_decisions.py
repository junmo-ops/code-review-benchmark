"""Project persisted scorer output, keeping each protocol's matching semantics."""


def note(text, path=None, line=None, side=None):
    return dict(text=text, path=path, line=line, side=side) if text else None


def _locate(text, opinions):
    found = [item for item in opinions if item and item['text'] == text]
    # A scorer that stored only text cannot distinguish identical comments.
    return found[0] if len(found) == 1 else note(text)


def references(dataset):
    if 'reference_comments' in dataset:
        return [note(c.get('text'), c.get('path'), c.get('start_line'), c.get('side'))
                for c in dataset['reference_comments']]
    if 'reference_review_comments' in dataset:
        return [note(c.get('text'), c.get('path'), c.get('line')) for c in dataset['reference_review_comments']]
    annotation = dataset.get('annotation', {})
    ids = set(annotation.get('substantive_comment_ids', []))
    return [note(c.get('body'), c.get('file'), c.get('line'))
            for c in annotation.get('comments', [])
            if (c.get('comment_id') in ids if ids else c.get('is_initiating_comment'))]


def item(kind, ref=None, answer=None, reason=None):
    return dict(kind=kind, reference=ref, answer=answer, reason=reason)


def aacr_decisions(result, answers):
    decisions = []
    matched = set()
    for row in result['comments']:
        ref = note(row.get('note'), row.get('path'), row.get('from_line'), row.get('side'))
        if not ref:
            continue
        hit = row.get('semantic_match')
        answer = _locate(row.get('matched_note'), answers)
        if hit is True and answer:
            matched.add(answer['text'])
        position = {True: '位置匹配', False: '位置未匹配'}.get(row.get('line_match'))
        kind = 'TP' if hit is True else 'FN' if hit is False else 'reference'
        decisions.append(item(kind, ref, answer, position))
    # Older exports can contain normalized or duplicate texts, so an unmatched
    # answer alone does not identify a scorer-recorded false positive.
    decisions.extend(item('answer', answer=a) for a in answers if a['text'] not in matched)
    return decisions


def martian_decisions(result, refs, answers):
    metrics = result['metrics']
    decisions = []
    for group, kind in [('true_positives', 'TP'), ('false_positives', 'FP'), ('false_negatives', 'FN')]:
        for row in metrics.get(group, []):
            decisions.append(item(kind, _locate(row.get('golden_comment'), refs),
                                  _locate(row.get('matched_candidate') or row.get('candidate'), answers),
                                  row.get('reasoning')))
    return decisions


def swe_decisions(result):
    humans = {c['comment_id']: note(c['body'], c.get('file'), c.get('line'))
              for c in result['human_comments']}
    agents = {c['comment_id']: note(c['body'], c.get('file_reference'), c.get('line_reference'))
              for c in result['agent_comments']}
    if 'alignment' in result:
        pairs = [(a, h) for a, h, *_ in result['alignment']['confirmed_pairs']]
    else:
        pairs = [(p['agent_id'], p['human_id']) for p in result['scores']['matches']]
    items = [item('TP', humans[h], agents[a]) for a, h in pairs]
    matched_humans = {h for _, h in pairs}
    matched_agents = {a for a, _ in pairs}
    items.extend(item('FN', ref) for h, ref in humans.items() if h not in matched_humans)
    # SWE records classifications (including PLAUSIBLE), not binary FP labels.
    judgments = {c['comment_id']: c for c in result['judge']['agent_classifications']}
    for aid, answer in agents.items():
        if aid not in matched_agents:
            decision = judgments.get(aid, {})
            items.append(item('answer', answer=answer, reason=' · '.join(filter(None, (
                decision.get('classification'), decision.get('reasoning'))))))
    return items

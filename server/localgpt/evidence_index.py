"""Literal, source-scoped navigation aids for the experimental answer writer.

An occurrence beside a numbered citation is not an entity-resolution decision.
References identify works, and do not supply their unseen findings.
"""
import re


def references(sources, limit=20):
    result = []
    for source in sources:
        text = source['text']
        starts = list(re.finditer(r'(?m)^\[(\d{1,3})\][ \t]+', text))
        entries = []
        for i, match in enumerate(starts):
            end = starts[i + 1].start() if i + 1 < len(starts) else len(text)
            boundary = re.search(r'\n[ \t]*\n|\n\[Source excerpt characters ', text[match.end():end])
            if boundary:
                end = match.end() + boundary.start()
            if end - match.start() <= 1400:
                entries.append((match[1], match.start(), end))
        for number, start, end in entries:
            if sum(n == number for n, _, _ in entries) != 1:
                continue  # A repeated local number has ambiguous provenance.
            mentions = []
            for match in re.finditer(r'\[' + number + r'\]', text):
                if any(a <= match.start() < b for _, a, b in entries):
                    continue
                a = max(text.rfind('\n', 0, match.start()) + 1, match.start() - 160)
                b = text.find('\n', match.end())
                b = min(len(text) if b < 0 else b, match.end() + 160)
                mentions.append({'text': text[a:b], 'start': a, 'end': b})
                if len(mentions) == 3:
                    break
            if mentions:
                result.append({'source_id': source['id'], 'number': number,
                               'reference': {'text': text[start:end], 'start': start, 'end': end},
                               'mentions': mentions})
                if len(result) == limit:
                    return result
    return result

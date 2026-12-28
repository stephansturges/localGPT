"""Fixed local speaker presets; no user-supplied paths or URLs."""
DEFAULTS = {'en': 'en-alba', 'fr': 'fr-estelle'}
CATALOG = [
    {'id': 'en-alba', 'language': 'en', 'name': 'Alba', 'speaker': 'alba', 'license': 'CC BY 4.0'},
    {'id': 'en-anna', 'language': 'en', 'name': 'Anna', 'speaker': 'anna', 'license': 'CC BY 4.0'},
    {'id': 'en-marius', 'language': 'en', 'name': 'Marius', 'speaker': 'marius', 'license': 'CC0'},
    {'id': 'en-phonon-gpu', 'language': 'en', 'name': 'Phonon · GPU (English)', 'speaker': 'phonon-default', 'license': 'Apache 2.0', 'engine': 'phonon-31m-en-gpu'},
    {'id': 'fr-estelle', 'language': 'fr', 'name': 'Estelle', 'speaker': 'estelle', 'license': 'CC0'},
    {'id': 'fr-alba', 'language': 'fr', 'name': 'Alba', 'speaker': 'alba', 'license': 'CC BY 4.0'},
    {'id': 'fr-marius', 'language': 'fr', 'name': 'Marius', 'speaker': 'marius', 'license': 'CC0'},
]
BY_ID = {v['id']: v for v in CATALOG}


def validate_choices(choices):
    if set(choices) != {'en', 'fr'}:
        raise ValueError('Choose one English voice and one French voice.')
    if any(v not in BY_ID or BY_ID[v]['language'] != lang for lang, v in choices.items()):
        raise ValueError('Choose a listed voice for each language.')
    return dict(choices)

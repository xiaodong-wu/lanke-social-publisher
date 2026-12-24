"""Create a source-backed device brief for U.S. consumer copy."""
import re


def build_content_plan(product):
    title = re.sub(r'\s+', ' ', product['title']).strip()
    model = product["model"]
    if not title or not model:
        raise ValueError('A model number and display name are required for this device')
    available = product['facts']['declared']
    themes = {
        'Power during wear': ('power_supply', 'battery'),
        'Fit at home': ('cap_fit', 'listed_net_weight'),
        'Controls within reach': ('controls', 'brightness', 'modes'),
        'Timer choices': ('timer_settings', 'auto_shut_off'),
    }
    return {
        'core_keyword': f'CAYAMA {model} {title}',
        'source_text': title,
        'source_url': product['canonical_url'],
        'buyer_intent': 'U.S. consumers comparing devices for a personal at-home routine',
        'related_topics': [theme for theme, keys in themes.items() if set(keys).intersection(available)],
        'lifestyle_direction': (
            f'Every post must show a real adult wearing the CAYAMA {model} correctly. '
            'Prioritize American or European men in everyday settings. '
            'No testimonials or before-and-after imagery.'
        ),
        'art_direction': (
            'Use authorized photography with a verified source. Include a clearly visible '
            'wearer in the final upload. Prefer a four-panel photo layout. A single '
            'wearer photo is acceptable. No cartoons, illustrations, synthetic people, '
            'virtual try-ons or product-only layouts. If provenance, model, wearing '
            'position or no-label eligibility is uncertain, stop before publication.'
        ),
        'instructions': (
            'Use American English and this specific model. Explain how its controls, fit or power '
            'source matter during an ordinary day. Distinguish a battery controller with a cord from '
            'an integrated battery. Preserve qualifiers and units. Avoid treatment, hair growth, '
            'clinical, regulatory and safety claims. Do not infer use schedules or make U.S. '
            'shipping, pricing, stock or warranty promises. Invite individual questions.'
        ),
    }

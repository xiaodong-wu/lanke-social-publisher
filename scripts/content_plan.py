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
        'lifestyle_direction': 'Feature adult men from the U.S. or Europe as the primary subjects of daily-life scenes. Show a plausible home routine for this exact model. No testimonials or before-and-after imagery.',
        'art_direction': (
            'Prefer verified original brand assets. Otherwise use clearly illustrated, '
            'non-photorealistic panels with linework and flat colors. Verify that neither '
            'platform requires a label for this asset before posting.'
        ),
        'instructions': (
            'Use American English and this specific model. Explain how its controls, fit or power '
            'source matter during an ordinary day. Distinguish a battery controller with a cord from '
            'an integrated battery. Preserve qualifiers and units. Avoid treatment, hair growth, '
            'clinical, regulatory and safety claims. Do not infer use schedules or make U.S. '
            'shipping, pricing, stock or warranty promises. Invite individual questions.'
        ),
    }

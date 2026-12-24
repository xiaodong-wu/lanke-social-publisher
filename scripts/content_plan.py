"""Create a source-backed device brief for U.S. consumer copy and image generation."""
import re


def _wear_connection(title, specs, highlights):
    """Distinguish a cabled battery controller from a battery inside the device."""
    power = specs.get('power_supply', '').lower()
    if re.search(r'\bwired\b', power):
        if 'rechargeable controller' in power:
            return ('Show a visible cable from the device to its external rechargeable '
                    'controller resting beside the wearer, with natural slack.')
        details = ' '.join([specs.get('controls', ''), *highlights]).lower()
        controller = ' through the inline controller' if 'inline controller' in details else ''
        return f'Show the power cable running from the device{controller} toward the power source.'
    if 'wireless' in title.lower() and 'integrated' in specs.get('battery', '').lower():
        return 'Show cordless wear with the battery inside the device. No charging lead or external controller.'
    return 'Copy only confirmed connections and accessories from the references. Do not infer wireless operation.'


def build_content_plan(product):
    title = re.sub(r'\s+', ' ', product['title']).strip()
    model = product["model"]
    if not title or not model:
        raise ValueError('A model number and display name are required for this device')
    available = product['facts']['declared']
    connection = _wear_connection(title, available, product.get('source_sections', {}).get('highlights', []))
    lifestyle = (
        f'Generate photorealistic scenes of fictional adults wearing the CAYAMA {model} {title} correctly. '
        'Prioritize American or European men in everyday scenes at home in the U.S.'
    )
    art = (
        'Create one square 2 x 2 photographic grid. Use the attached official product image '
        'as the visual reference for the device only. Match its silhouette, material, colors, '
        'existing branding, controls and fit in every panel. Keep the device clearly visible.'
    )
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
        'lifestyle_direction': lifestyle,
        'art_direction': art,
        'image_prompt': (
            f'{lifestyle} {art} {connection} '
            'Show four candid moments in a consistent home interior. A man reads on the couch, '
            'uses a tablet by a window, works at a laptop and watches TV from an armchair. '
            'Vary the camera angles. Use soft daylight, natural skin texture and realistic proportions. '
            'No cartoons, illustrations, product-only panels, added text, captions, watermarks, '
            'testimonials, medical claims or before-and-after comparisons.'
        ),
        'instructions': (
            'Use American English and this specific model. Explain how its controls, fit or power '
            'source matter during an ordinary day. Distinguish a battery controller with a cord from '
            'an integrated battery. Preserve qualifiers and units. Avoid treatment, hair growth, '
            'clinical, regulatory and safety claims. Do not infer use schedules or make U.S. '
            'shipping, pricing, stock or warranty promises. Invite individual questions.'
        ),
    }

"""Exercise the product-specific generation brief without fetching or creating images."""
import unittest

from content_plan import build_content_plan


def plan(model, title, highlights=(), **specs):
    return build_content_plan({
        'model': model, 'title': title, 'facts': {'declared': specs},
        'canonical_url': f'https://www.cayamahair.com/products/{model.lower()}-example.html',
        'source_sections': {'highlights': highlights},
    })


class ImagePlanTests(unittest.TestCase):
    def test_reviewed_model_and_home_scenes(self):
        result = plan('C09', 'Wireless Laser + LED Helmet', battery='3000 mAh, 3.7 V integrated battery')
        prompt = result['image_prompt']
        self.assertIn(result['core_keyword'], prompt)
        self.assertIn(result['lifestyle_direction'], prompt)
        self.assertIn(result['art_direction'], prompt)
        self.assertIn('attached official product image', prompt)
        self.assertIn('photorealistic', prompt)
        self.assertIn('American or European men', prompt)
        self.assertIn('at home', prompt)
        self.assertIn('2 x 2', prompt)
        self.assertIn('No cartoons', prompt)
        self.assertIn('cordless wear', prompt)
        self.assertIn('Power during wear', result['related_topics'])

    def test_cabled_battery_is_distinct_from_integrated_battery(self):
        for model in ('C05', 'C06'):
            prompt = plan(model, 'Laser + LED Cap',
                          power_supply='Wired connection to a 5000 mAh rechargeable controller')['image_prompt']
            self.assertIn('visible cable', prompt)
            self.assertIn('external rechargeable controller', prompt)
            self.assertNotIn('cordless wear', prompt)
        prompt = plan('C07', 'True Wireless LED Cap', battery='2 × 5000 mAh integrated modules')['image_prompt']
        self.assertIn('cordless wear', prompt)
        self.assertNotIn('visible cable', prompt)

    def test_controller_requires_product_evidence(self):
        specs = {'power_supply': 'Wired, 12 V / 2 A'}
        for source in ({'controls': 'Inline controller for light mode and timer'},
                       {'highlights': ['The inline controller steps from P1 to P5.']}):
            prompt = plan('C08', 'Wired LED Cap', **source, **specs)['image_prompt']
            self.assertIn('through the inline controller', prompt)
        prompt = plan('C08', 'Wired LED Cap', **specs)['image_prompt']
        self.assertIn('power cable', prompt)
        self.assertNotIn('inline controller', prompt)

    def test_unknown_supply_does_not_invent_wiring(self):
        prompt = plan('C99', 'LED Cap', charging_input='USB-C')['image_prompt']
        self.assertNotIn('cordless wear', prompt)
        self.assertNotIn('power cable', prompt)
        self.assertIn('only confirmed connections', prompt)


if __name__ == '__main__':
    unittest.main()

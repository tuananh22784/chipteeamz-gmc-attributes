import json
import tempfile
import unittest
from pathlib import Path
from gmc_supplemental_writer import apply_frozen_lock


def product(i, v='Black'):
    x = f'shopify_US_1234_{i}'
    return {'id':x,'offerId':x,'contentLanguage':'en','feedLabel':'US','productAttributes':{'color':v},'rule_keys':{'COLOR':[f'COLOR:ITEM:{x}']}}

class FrozenPilotTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name)/'lock.json'
        self.items = [product('01'),product('02')]
        self.path.write_text(json.dumps({'account':'535067632','items':self.items}))

    def test_exact_items_pass(self):
        self.assertEqual(apply_frozen_lock(list(reversed(self.items)),self.path),self.items)

    def test_changed_value_rejected(self):
        with self.assertRaisesRegex(ValueError,'changed attributes'):
            apply_frozen_lock([product('01','Blue'),self.items[1]],self.path)

    def test_changed_rule_rejected(self):
        changed=json.loads(json.dumps(self.items))
        changed[0]['rule_keys']['COLOR']=['OTHER']
        with self.assertRaisesRegex(ValueError,'changed attributes'):
            apply_frozen_lock(changed,self.path)

    def test_missing_item_rejected(self):
        with self.assertRaisesRegex(ValueError,'no longer eligible'):
            apply_frozen_lock([self.items[0]],self.path)

    def test_duplicate_lock_rejected(self):
        self.path.write_text(json.dumps({'account':'535067632','items':[self.items[0],self.items[0]]}))
        with self.assertRaisesRegex(ValueError,'Duplicate item'):
            apply_frozen_lock(self.items,self.path)

    def test_account_rejected(self):
        self.path.write_text(json.dumps({'account':'wrong','items':self.items}))
        with self.assertRaisesRegex(ValueError,'account mismatch'):
            apply_frozen_lock(self.items,self.path)

if __name__=='__main__': unittest.main()

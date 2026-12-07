"""Material learning integration regression: never lose the approved rule input."""
import csv
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from staff_learning import (read_material_rules_snapshot,report)

FIELDS=['rule_key','scope','item_id','style_key','confirmed_style',
        'confirmed_material','source','approved_at']


def fixture(root, rules, declared=None):
    root=Path(root)
    with (root/'sheet_approved_rules.csv').open('w',newline='',encoding='utf-8-sig') as f:
        w=csv.DictWriter(f,fieldnames=FIELDS)
        w.writeheader();w.writerows(rules)
    (root/'material_sheet_sync_summary.json').write_text(json.dumps({
        'approved_rules':len(rules) if declared is None else declared
    }),encoding='utf-8')


class MaterialSnapshotV36(unittest.TestCase):
    def test_exact_real_world_generic_women_style_learning(self):
        with tempfile.TemporaryDirectory() as tmp:
            rows=[];rules=[]
            for pid in ('7521610563682','7493785780322'):
                item=f'shopify_US_{pid}_11111111111111'
                rows.append({'id':item,'shopify_product_id':pid,
                             'variant_style':'Women','shopify_status':'SHOPIFY_VERIFIED'})
                rules.append({'rule_key':'PRODUCT:'+pid,'scope':'PRODUCT',
                              'item_id':item,'style_key':'short sleeve polo shirt',
                              'confirmed_style':'Short Sleeve Polo Shirt',
                              'confirmed_material':'Polyester','source':'GOOGLE_SHEETS_STAFF',
                              'approved_at':'2026-12-07T00:00:00Z'})
            fixture(tmp,rules)
            loaded=read_material_rules_snapshot(tmp)
            report(tmp,rows,[],loaded)
            report_data=json.loads((Path(tmp)/'staff_learning_summary.json').read_text())
            self.assertEqual(report_data['material_rules_seen'],2)
            self.assertEqual(report_data['material_style_suggestions'],1)
            self.assertEqual(report_data['auto_approved_from_learning'],0)

    def test_missing_snapshot_fails_closed(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaisesRegex(RuntimeError,'MATERIAL_RULE_SNAPSHOT_MISSING'):
                read_material_rules_snapshot(tmp)

    def test_bad_schema_fails_closed(self):
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp)/'sheet_approved_rules.csv').write_text('rule_key,scope\\n')
            (Path(tmp)/'material_sheet_sync_summary.json').write_text('{"approved_rules":0}')
            with self.assertRaisesRegex(RuntimeError,'MATERIAL_RULE_SNAPSHOT_SCHEMA_INVALID'):
                read_material_rules_snapshot(tmp)

    def test_stale_snapshot_fails_closed(self):
        with tempfile.TemporaryDirectory() as tmp:
            fixture(tmp,[],declared=11)
            with self.assertRaisesRegex(RuntimeError,'MATERIAL_RULE_SNAPSHOT_COUNT_MISMATCH'):
                read_material_rules_snapshot(tmp)

    def test_duplicate_rule_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            row={'rule_key':'PRODUCT:10','scope':'PRODUCT','item_id':'shopify_US_10_11',
                 'style_key':'polo','confirmed_style':'Polo',
                 'confirmed_material':'Polyester','source':'STAFF','approved_at':'2026-12-07'}
            fixture(tmp,[row,row])
            with self.assertRaisesRegex(RuntimeError,'MATERIAL_RULE_SNAPSHOT_DUPLICATE_OR_EMPTY_KEY'):
                read_material_rules_snapshot(tmp)

    def test_zero_rules_valid_when_material_summary_zero(self):
        with tempfile.TemporaryDirectory() as tmp:
            fixture(tmp,[])
            self.assertEqual(read_material_rules_snapshot(tmp),[])

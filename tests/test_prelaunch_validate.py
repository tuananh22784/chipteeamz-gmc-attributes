import csv,json,sys,tempfile,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from prelaunch_validate import validate
from material_product_queue import FIELDS
class PrelaunchValidatorTest(unittest.TestCase):
    def test_valid_and_duplicate_checks(self):
        with tempfile.TemporaryDirectory() as d:
            s=Path(d)/'summary.json';q=Path(d)/'queue.csv'
            s.write_text(json.dumps({'candidate_groups':1,'candidate_variant_rows':2,'pending_group_review_after':1,'pending_material_before':21,'approved_groups':0,'new_item_rules':0,'gmc_write':False}))
            row={k:'' for k in FIELDS};row.update(group_id='MATERIAL:PRODUCT:22:abc',shopify_product_id='22',variant_count='2',item_ids='shopify_US_22_1|shopify_US_22_2',status='PENDING')
            with q.open('w',newline='') as f:
                w=csv.DictWriter(f,fieldnames=FIELDS);w.writeheader();w.writerow(row)
            self.assertTrue(validate(s,q)['structural_check_passed'])
            row['item_ids']='shopify_US_22_1|shopify_US_22_1'
            with q.open('w',newline='') as f:
                w=csv.DictWriter(f,fieldnames=FIELDS);w.writeheader();w.writerow(row)
            self.assertFalse(validate(s,q)['structural_check_passed'])

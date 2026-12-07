import unittest
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from unified_rules import augment, rulebook

class StaffProductGenericStyleTests(unittest.TestCase):
    def setUp(self):
        self.rules=rulebook()
        augment.staff_rules={
          'PRODUCT:7521610563682':{'scope':'PRODUCT','rule_key':'PRODUCT:7521610563682','confirmed_style':'Short Sleeve Polo Shirt','confirmed_material':'Polyester'},
          'PRODUCT:7493785780322':{'scope':'PRODUCT','rule_key':'PRODUCT:7493785780322','confirmed_style':'Short Sleeve Polo Shirt','confirmed_material':'Polyester'},
        }
    def row(self,pid,style='Women',status='SHOPIFY_VERIFIED',current_material=''):
        return {'id':f'shopify_US_{pid}_42606159986786','shopify_product_id':pid,'shopify_status':status,
          'variant_style':style,'style_resolved':style,'title':'Bowling shirt / Women',
          'current_material':current_material,'current_color':'One color','current_pattern':'',
          'approved_color':'','approved_pattern':'','approved_material':'','review_reason':'material_not_explicit_or_ambiguous'}
    def test_two_staff_approved_women_polos(self):
        for pid in ('7521610563682','7493785780322'):
            with self.subTest(pid=pid):
                r=augment(self.row(pid),self.rules)
                self.assertEqual(r['approved_material'],'Polyester')
                self.assertEqual(r['material_decision'],'STAFF_APPROVED_READ_ONLY')
                self.assertEqual(r['material_matched_subtype'],'Short Sleeve Polo Shirt')
                self.assertEqual(r['material_rule_id'],'PRODUCT:'+pid)
    def test_specific_conflicting_style_still_blocked(self):
        r=augment(self.row('7521610563682','Hoodie'),self.rules)
        self.assertNotEqual(r.get('material_decision'),'STAFF_APPROVED_READ_ONLY')
    def test_shopify_unverified_still_blocked(self):
        r=augment(self.row('7521610563682',status='SHOPIFY_UNVERIFIED'),self.rules)
        self.assertEqual(r['approved_material'],'')
    def test_existing_material_still_untouched(self):
        r=augment(self.row('7521610563682',current_material='100% cotton'),self.rules)
        self.assertEqual(r['approved_material'],'')
        self.assertNotEqual(r.get('material_decision'),'STAFF_APPROVED_READ_ONLY')
    def test_item_rule_takes_precedence(self):
        pid='7521610563682';row=self.row(pid)
        augment.staff_rules['ITEM:'+row['id']]={'scope':'ITEM','rule_key':'ITEM:'+row['id'],'confirmed_style':'T-shirt','confirmed_material':'Cotton'}
        r=augment(row,self.rules)
        self.assertEqual(r['approved_material'],'Cotton')

if __name__=='__main__': unittest.main()

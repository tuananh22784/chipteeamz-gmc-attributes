import sys,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from material_product_queue import material_candidates,process_reviews,canonical

def p(vid,pid='4444373516386',style=''):
    return {'item_id':f'shopify_US_{pid}_{vid}','shopify_product_id':pid,
            'shopify_variant_id':str(vid),'product_title':'Custom Shirt',
            'resolved_style':style,'scope':'ITEM','status':'PENDING'}
def a(x,approved='',current='',status='SHOPIFY_VERIFIED'):
    return {'id':x['item_id'],'shopify_product_id':x['shopify_product_id'],
            'approved_material':approved,'current_material':current,'shopify_status':status}
class MaterialProductQueueTest(unittest.TestCase):
    def setUp(self):
        self.items=[p('31740268970082'),p('31740268314722')]
        self.audit=[a(x) for x in self.items]
    def group(self):
        result=material_candidates(self.items,self.audit)
        self.assertEqual(len(result),1)
        return result[0]
    def test_real_shape_canonical_id(self):
        self.assertEqual(canonical(self.items[0]),'4444373516386')
        with self.assertRaises(ValueError): canonical({**self.items[0],'shopify_variant_id':'42'})
    def test_one_confirmed_group_creates_two_item_rules_and_histories(self):
        g=self.group()
        approval={**g,'same_material_verified':'YES','confirmed_style':'T-shirt','confirmed_material':'100% Polyester','status':'APPROVE'}
        q,r,h,done,s=process_reviews([approval],[g],self.items,[],[])
        self.assertEqual((len(q),len(r),len(h),len(done)),(0,2,2,2))
        self.assertEqual({x['rule_key'] for x in r},{'ITEM:'+x['item_id'] for x in self.items})
        self.assertEqual(s['new_item_rules'],2)
    def test_explicit_verification_is_required(self):
        g=self.group()
        approval={**g,'confirmed_style':'T-shirt','confirmed_material':'Cotton','status':'APPROVE'}
        q,r,h,done,s=process_reviews([approval],[g],self.items,[],[])
        self.assertEqual((len(q),len(r),s['blocked_groups']),(1,0,1))
        self.assertIn('REQUIRES_EXPLICIT',q[0]['validation_message'])
    def test_conflicting_styles_never_group(self):
        x=[p('1',style='T-shirt'),p('2',style='Hoodie')]
        self.assertEqual(material_candidates(x,[a(t) for t in x]),[])
    def test_known_material_never_group(self):
        self.assertEqual(material_candidates(self.items,[a(self.items[0]),a(self.items[1],approved='Cotton')]),[])
    def test_partial_audit_never_group(self):
        third=p('3')
        self.assertEqual(material_candidates(self.items,self.audit+[a(third)]),[])
    def test_stale_membership_must_not_apply(self):
        g=self.group();broken={**g,'item_ids':'shopify_US_4444373516386_88'}
        with self.assertRaises(ValueError):process_reviews([broken],[g],self.items,[],[])
    def test_group_rule_conflict_rejected(self):
        g=self.group();approval={**g,'same_material_verified':'YES','confirmed_style':'T-shirt','confirmed_material':'Cotton','status':'APPROVE'}
        old=[{'rule_key':'ITEM:'+self.items[0]['item_id'],'confirmed_material':'Polyester','confirmed_style':'T-shirt'}]
        q,r,h,done,s=process_reviews([approval],[g],self.items,old,[])
        self.assertEqual(len(r),1);self.assertIn('ITEM_RULE_CONFLICT',q[0]['validation_message'])
if __name__=='__main__':unittest.main()

class RecoveryTest(unittest.TestCase):
    def test_durable_rules_without_history_are_recovered(self):
        rows=[p('1'),p('2')]
        g=material_candidates(rows,[a(x) for x in rows])[0]
        approval={**g,'same_material_verified':'YES','confirmed_style':'T-shirt','confirmed_material':'Cotton','status':'APPROVE'}
        _,rules,_,_,_=process_reviews([approval],[g],rows,[],[])
        q,rr,h,done,stats=process_reviews([approval],[],[],rules,[])
        self.assertEqual(len(q),0)
        self.assertEqual(len(rr),2)
        self.assertEqual(len(h),2)
        self.assertEqual(stats['approved_groups'],1)
    def test_stale_unmatched_group_not_silently_approved(self):
        rows=[p('1'),p('2')]
        g=material_candidates(rows,[a(x) for x in rows])[0]
        approval={**g,'same_material_verified':'YES','confirmed_style':'T-shirt','confirmed_material':'Cotton','status':'APPROVE'}
        q,rr,h,done,stats=process_reviews([approval],[],[],[],[])
        self.assertEqual((len(q),len(rr)),(1,0))
        self.assertEqual(q[0]['status'],'STALE_REVIEW')

class OperationalSafetyTest(unittest.TestCase):
    def test_staff_note_survives_changed_membership(self):
        rows=[p('1'),p('2')];g=material_candidates(rows,[a(x) for x in rows])[0]
        edited={**g,'staff_note':'Needs supplier confirmation','status':'PENDING'}
        q,r,h,done,stats=process_reviews([edited],[],[],[],[])
        self.assertEqual(len(q),1)
        self.assertEqual(q[0]['staff_note'],'Needs supplier confirmation')
        self.assertEqual(q[0]['status'],'STALE_REVIEW')
        self.assertEqual((r,h,done),([],[],set()))
    def test_partial_staff_entry_survives_changed_membership(self):
        rows=[p('1'),p('2')];g=material_candidates(rows,[a(x) for x in rows])[0]
        edited={**g,'confirmed_material':'Cotton','status':'PENDING'}
        q,_,_,_,_=process_reviews([edited],[],[],[],[])
        self.assertEqual(q[0]['confirmed_material'],'Cotton')
        self.assertEqual(q[0]['status'],'STALE_REVIEW')
    def test_stale_approval_without_durable_rules_quarantined(self):
        rows=[p('1'),p('2')];g=material_candidates(rows,[a(x) for x in rows])[0]
        edited={**g,'status':'APPROVE','same_material_verified':'YES','confirmed_style':'T-shirt','confirmed_material':'Cotton'}
        q,r,h,done,_=process_reviews([edited],[],[],[],[])
        self.assertEqual(q[0]['status'],'STALE_REVIEW')
        self.assertEqual((r,h,done),([],[],set()))
    def test_duplicate_durable_rule_keys_block_processing(self):
        rows=[p('1'),p('2')];g=material_candidates(rows,[a(x) for x in rows])[0]
        dup={'rule_key':'ITEM:'+rows[0]['item_id'],'confirmed_material':'Cotton','confirmed_style':'T-shirt'}
        with self.assertRaisesRegex(ValueError,'DUPLICATE_APPROVED'):
            process_reviews([g],[g],rows,[dup,dup],[])

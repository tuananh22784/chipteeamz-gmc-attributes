import unittest,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent.parent))
from pattern_group_queue import group_records,process_group_approvals,canonical_pattern_product_id

def p(pid, title, item=None):
    if item is None:
        item = pid if pid.startswith('shopify_') else 'shopify_US_'+pid+'_100'
    variant = item.rsplit('_',1)[-1]
    return {'attribute':'PATTERN','product_id':pid,'item_id':item,
            'variant_id':variant,'product_title':title,'scope':'PRODUCT','status':'PENDING','suggested_value':''}

class GroupTests(unittest.TestCase):
    def test_real_merchant_ids_same_product_different_variants(self):
        product='10315597283426'
        a=p(product,'Custom American Flag Smoke Strike HNT621','shopify_US_'+product+'_50532863148130')
        b=p(product,'Custom American Flag Smoke Strike HNT621','shopify_US_'+product+'_50532863377506')
        g=group_records([a,b])
        self.assertEqual(len(g),1)
        self.assertEqual(g[0]['product_ids'],product)
        self.assertEqual(g[0]['product_count'],'1')

    def test_full_item_id_in_product_id_is_normalized(self):
        a=p('shopify_US_10315597283426_50532863148130','American Flag Smoke HNT621')
        self.assertEqual(canonical_pattern_product_id(a),'10315597283426')

    def test_merchant_product_mismatch_is_rejected(self):
        bad=p('999','American Flag Smoke HNT621','shopify_US_10315597283426_50532863148130')
        with self.assertRaisesRegex(ValueError,'MERCHANT_PRODUCT_ID_MISMATCH'):
            group_records([bad])

    def test_merchant_variant_mismatch_is_rejected(self):
        bad=p('10315597283426','American Flag Smoke HNT621','shopify_US_10315597283426_50532863148130')
        bad['variant_id']='50532863377506'
        with self.assertRaisesRegex(ValueError,'MERCHANT_VARIANT_ID_MISMATCH'):
            group_records([bad])

    def test_different_product_ids_are_not_variants(self):
        a=p('10315597283426','Flag Smoke HNT621','shopify_US_10315597283426_50532863148130')
        b=p('10315597283427','Flag Smoke HNT621','shopify_US_10315597283427_50532863377506')
        g=group_records([a,b])
        self.assertEqual(sorted('|'.join(x['product_ids'] for x in g).split('|')),['10315597283426','10315597283427'])  # distinct Shopify products, even if proposed as same design group

    def test_group_exact_code_matching_design(self):
        x=[p('11','Blue Flame Skull Bowling Polo NQS1234'),p('22','Red Flame Skull Bowling Jersey NQS1234')]
        g=group_records(x)
        self.assertEqual(len(g),1)
        self.assertEqual(g[0]['product_ids'],'11|22')

    def test_separate_unrelated_same_code(self):
        g=group_records([p('11','Leopard Butterfly Bowling Shirt NQS1234'),p('22','Golden Duck Fishing Shirt NQS1234')])
        self.assertEqual(len(g),2)

    def test_no_cross_product_guess_without_code(self):
        g=group_records([p('11','Leopard Butterfly Bowling Shirt'),p('22','Leopard Butterfly Bowling Shirt')])
        self.assertEqual(len(g),2)

    def test_same_product_variant_one_group(self):
        g=group_records([p('11','Leopard Butterfly NQS1234','shopify_US_11_1'),p('11','Leopard Butterfly NQS1234','shopify_US_11_2')])
        self.assertEqual(len(g),1)

    def test_approve_creates_product_rules_and_history(self):
        pending=[p('11','Blue Flame Skull NQS1234'),p('22','Red Flame Skull NQS1234')]
        g=group_records(pending)[0];g['confirmed_value']='Splatter';g['status']='APPROVE'
        rest,rules,hist,n=process_group_approvals([g],group_records(pending),{x['product_id']:x for x in pending},[],[])
        self.assertEqual((n,len(rules),len(hist),len(rest)),(1,2,2,0))
        self.assertEqual({r['rule_key'] for r in rules},{'PATTERN:PRODUCT:11','PATTERN:PRODUCT:22'})

    def test_conflict_fails_closed(self):
        pends=[p('11','Blue Flame Skull NQS1234')];group=group_records(pends)[0];group['confirmed_value']='Argyle';group['status']='APPROVE'
        rules=[{'rule_key':'PATTERN:PRODUCT:11','confirmed_value':'Floral'}]
        with self.assertRaisesRegex(ValueError,'STAFF_RULE_CONFLICT'):
            process_group_approvals([group],group_records(pends),{'11':pends[0]},rules,[])

    def test_changed_membership_quarantines(self):
        old=group_records([p('11','Blue Flame Skull NQS1234'),p('22','Red Flame Skull NQS1234')])[0]
        old['confirmed_value']='Argyle';old['status']='APPROVE'
        cur=group_records([p('11','Blue Flame Skull NQS1234')])
        remain,rules,hist,n=process_group_approvals([old],cur,{'11':p('11','Blue Flame Skull NQS1234')},[],[])
        self.assertEqual((len(rules),n),(0,0))
        self.assertEqual([x['status'] for x in remain if x['group_id']==old['group_id']],['STALE_REVIEW'])

if __name__=='__main__':unittest.main()

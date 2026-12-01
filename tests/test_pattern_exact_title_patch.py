import unittest
from pattern_group_queue import group_records,similar,process_group_approvals
class TestExactTitleGroups(unittest.TestCase):
    def row(self,pid,title):
        return dict(attribute='PATTERN',product_id=pid,item_id=f'shopify_US_{pid}_{int(pid)+1000}',product_title=title,status='PENDING',suggested_value='')
    def test_same_design_title_different_variant_suffix(self):
        a=self.row('1001','Custom Black and Blue Leopard Bowling Jerseys NQS914, Women XL')
        b=self.row('1002','Custom Black and Blue Leopard Bowling Jerseys NQS914, Men S')
        gs=group_records([a,b]);self.assertEqual(len(gs),1);self.assertEqual(gs[0]['product_count'],'2')
    def test_different_artwork_remains_split(self):
        a=self.row('1001','Custom Red Dragon Bowling BDT508, Men XL')
        b=self.row('1002','Custom Blue Dragon Bowling BDT508, Men S')
        self.assertEqual(len(group_records([a,b])),2)
    def test_approval_creates_product_rules_once(self):
        a=self.row('1001','Leopard Bowling NQS914, Men XL')
        b=self.row('1002','Leopard Bowling NQS914, Women S')
        g=group_records([a,b])[0];g['status']='APPROVE';g['confirmed_value']='Leopard Print'
        products={'1001':a,'1002':b}
        _,rules,hist,_=process_group_approvals([g],[g],products,[],[])
        self.assertEqual(len(rules),2);self.assertEqual(len(hist),2)
        _,rules2,hist2,_=process_group_approvals([g],[g],products,rules,hist)
        self.assertEqual((len(rules2),len(hist2)),(0,0))
if __name__=='__main__':unittest.main()

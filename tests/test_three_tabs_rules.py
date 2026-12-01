import unittest,sys,tempfile
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import material_sheet_sync as m
import attribute_sheet_sync as a
from pattern_group_queue import group_records

class ThreeTabs(unittest.TestCase):
    def material_row(self, variant, pid='4444373516386', **opts):
        r={'id':f'shopify_US_{pid}_{variant}','shopify_product_id':pid,'shopify_variant_id':variant,
           'shopify_status':'SHOPIFY_VERIFIED','material_decision':'REVIEW_MISSING_STYLE',
           'approved_material':'','current_material':'','title':'Oregon Elk hunting over size shirts',
           'variant_style':'','style_resolved':''}
        r.update(opts);return r
    def test_product_material_one_pending_for_two_variants(self):
        rows=[self.material_row('31740268314722'),self.material_row('31740268970082')]
        with tempfile.TemporaryDirectory() as tmp:
            file=Path(tmp)/'audit.csv'; m.export_csv(file,rows,list(rows[0]))
            tasks=m.build_pending(file)
        self.assertEqual(len(tasks),1)
        self.assertEqual(tasks[0]['scope'],'PRODUCT')
        p=tasks[0];p['confirmed_style']='Oversize Shirt';p['confirmed_material']='100% Polyester';p['status']='APPROVE'
        pending,rules,hist,stat=m.ingest([p],[],[])
        self.assertEqual((len(pending),len(rules),len(hist)),(0,1,1))
        self.assertEqual(rules[0]['rule_key'],'PRODUCT:4444373516386')
        pending,rules2,hist2,stat=m.ingest([p],rules,hist)
        self.assertEqual((len(rules2),len(hist2)),(1,1))
    def test_edited_item_kept_when_migrating(self):
        rows=[self.material_row('31740268314722'),self.material_row('31740268970082')]
        old=[{'item_id':rows[0]['id'],'scope':'ITEM','confirmed_material':'100% Cotton','confirmed_style':'Oversize Shirt','status':'PENDING'}]
        with tempfile.TemporaryDirectory() as tmp:
            file=Path(tmp)/'audit.csv';m.export_csv(file,rows,list(rows[0]))
            tasks=m.build_pending(file,old)
        self.assertEqual(len(tasks),2)
        self.assertEqual(tasks[0]['scope'],'ITEM')
        self.assertEqual(tasks[0]['confirmed_material'],'100% Cotton')
    def test_material_scope_product_bad_pid_rejected(self):
        p={'item_id':'shopify_US_444_222','shopify_product_id':'111','scope':'PRODUCT','status':'APPROVE','confirmed_style':'Polo','confirmed_material':'100% Cotton'}
        self.assertEqual(m.validate_pending(p),'PRODUCT_ID_MISMATCH')
    def pattern_row(self,pid,title,vid='500'):
        return {'item_id':f'shopify_US_{pid}_{vid}','product_id':pid,'variant_id':vid,'product_title':title,
                'attribute':'PATTERN','scope':'PRODUCT','confirmed_value':'','status':'PENDING','suggested_value':'','staff_note':''}
    def test_pattern_group_in_pending_and_rules(self):
        old=[self.pattern_row('1111','Custom Blue Leopard Bowling Shirt BDT505'),self.pattern_row('2222','Custom Blue Leopard Bowling Shirt BDT505')]
        result=a.group_pattern_pending(old)
        self.assertEqual(len(result),1)
        self.assertEqual(result[0]['scope'],'PRODUCT_GROUP')
        p=result[0];p['confirmed_value']='Leopard Print';p['status']='APPROVE'
        byid={o['item_id']:{'shopify_product_id':o['product_id'],'shopify_variant_id':o['variant_id']} for o in old}
        self.assertEqual(a.validate(p,byid[p['item_id']]),'VALID')
        remain,rules,hist,stats=a.ingest([p],[],[],byid)
        self.assertEqual((len(remain),len(rules),len(hist)),(0,2,2))
        remain,rules,hist,stats=a.ingest([p],rules,hist,byid)
        self.assertEqual((len(rules),len(hist)),(2,2))
    def test_NBT914_never_merged(self):
        old=[self.pattern_row('1111','Black Blue Leopard Bowling NBT914'),self.pattern_row('2222','Black Blue Leopard Bowling NBT914')]
        self.assertEqual(len(a.group_pattern_pending(old)),2)
    def test_color_remains_variant_scope(self):
        old=[{'item_id':'shopify_US_123_111','product_id':'123','variant_id':'111','attribute':'COLOR','scope':'ITEM','status':'PENDING'}]
        self.assertEqual(a.key_of(old[0]),'COLOR:ITEM:shopify_US_123_111')

if __name__=='__main__':unittest.main()

class VisibilityTest(unittest.TestCase):
    def test_only_three_employee_tabs_visible(self):
        class Mock:
            def __init__(self):self.saved=[]
            def call(self,method,url,**kw):
                if method=='GET':
                    return {'sheets':[{'properties':{'sheetId':i,'title':t,'hidden':False}}
                       for i,t in enumerate(['Pending_Material','Pending_Color','Pending_Pattern','Approved_Rules','History','Approved_Attributes','Attribute_History','Review_Material_Product','Review_Pattern_Queue'])]}
                self.saved.append(kw['json']['requests']);return {}
        sheet=Mock();a.configure_employee_tab_visibility(sheet)
        self.assertEqual(len(sheet.saved[0]),6)
        self.assertTrue(all(r['updateSheetProperties']['properties']['hidden'] for r in sheet.saved[0]))

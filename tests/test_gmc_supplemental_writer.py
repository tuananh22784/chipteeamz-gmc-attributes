import unittest
from gmc_supplemental_writer import build_staff_plan, resource_id, write_pilot


def row(pid='123', vid='456', **kw):
    x={'id':f'shopify_US_{pid}_{vid}', 'shopify_product_id':pid, 'shopify_variant_id':vid,
       'language':'en','feed_label':'US','approved_color':'Blue','approved_pattern':'',
       'approved_material':'','material_decision':''}
    x.update(kw)
    return x


class FakeClient:
    def __init__(self, source_type='supplemental', primary=200, patch=404, insert=200):
        self.calls=[];self.source_type=source_type;self.primary=primary;self.patch_status=patch;self.insert_status=insert
    def source(self, source):
        self.calls.append('source')
        config={'input':'API'}
        config['supplementalProductDataSource' if self.source_type=='supplemental' else 'primaryProductDataSource']={}
        return 200,config
    def product(self,account,p):
        self.calls.append('get')
        return self.primary, {'offerId':p['offerId'], 'productAttributes':p['productAttributes']}
    def patch(self,account,source,p):
        self.calls.append('patch')
        return self.patch_status, {}
    def insert(self,account,source,p):
        self.calls.append('insert')
        return self.insert_status, {}


class WriterTests(unittest.TestCase):
    def test_color_staff_only(self):
        p=build_staff_plan([row()], [{'attribute':'COLOR','scope':'ITEM','item_id':'shopify_US_123_456','confirmed_value':'Blue','source':'GOOGLE_SHEETS_STAFF','rule_key':'C1'}],[])
        self.assertEqual(p[0]['productAttributes'], {'color':'Blue'})
    def test_no_approval_no_write(self):
        self.assertEqual(build_staff_plan([row()],[],[]),[])
    def test_historical_id_skipped(self):
        self.assertEqual(build_staff_plan([{'id':'legacy-sku','shopify_product_id':'','shopify_variant_id':''}],[],[]),[])
    def test_wrong_shopify_id_rejected(self):
        with self.assertRaises(ValueError):build_staff_plan([row(shopify_product_id='other')],[],[])
    def test_duplicate_rejected(self):
        with self.assertRaises(ValueError):build_staff_plan([row(),row()],[],[])
    def test_conflicting_rule_rejected(self):
        with self.assertRaises(ValueError):build_staff_plan([row()], [{'attribute':'COLOR','scope':'ITEM','item_id':'shopify_US_123_456','confirmed_value':'Red','source':'GOOGLE_SHEETS_STAFF','rule_key':'C1'}],[])
    def test_material_product_scope(self):
        mat=[{'rule_key':'PRODUCT:123','scope':'PRODUCT','confirmed_material':'Polyester','source':'GOOGLE_SHEETS_STAFF'}]
        p=build_staff_plan([row(approved_color='',approved_material='Polyester',material_decision='STAFF_APPROVED_READ_ONLY')],[],mat)
        self.assertEqual(p[0]['productAttributes'],{'material':'Polyester'})
    def test_material_style_not_exported_without_exact_validation(self):
        mat=[{'rule_key':'STYLE:polo','scope':'STYLE','confirmed_material':'Polyester','source':'GOOGLE_SHEETS_STAFF','style_key':'polo'}]
        with self.assertRaises(ValueError):build_staff_plan([row(approved_color='',approved_material='Polyester',material_decision='STAFF_APPROVED_READ_ONLY')],[],mat)
    def test_processed_product_must_exist(self):
        c=FakeClient(primary=404)
        p={'id':'shopify_US_123_456','offerId':'shopify_US_123_456','contentLanguage':'en','feedLabel':'US','productAttributes':{'color':'Blue'}}
        result=write_pilot(c,[p],'535067632','accounts/535067632/dataSources/2',1)
        self.assertEqual(result[0]['status'],'BLOCKED_PRIMARY_PRODUCT_MISSING')
        self.assertNotIn('insert',c.calls)
    def test_patch_first_insert_on_404_only(self):
        c=FakeClient()
        p={'id':'shopify_US_123_456','offerId':'shopify_US_123_456','contentLanguage':'en','feedLabel':'US','productAttributes':{'color':'Blue'}}
        r=write_pilot(c,[p],'535067632','accounts/535067632/dataSources/2',1)
        self.assertEqual(c.calls,['source','get','patch','insert'])
        self.assertEqual(r[0]['status'],'INPUT_ACCEPTED')
    def test_patch_success_no_replace(self):
        c=FakeClient(patch=200)
        p={'id':'shopify_US_123_456','offerId':'shopify_US_123_456','contentLanguage':'en','feedLabel':'US','productAttributes':{'color':'Blue'}}
        write_pilot(c,[p],'535067632','accounts/535067632/dataSources/2',1)
        self.assertNotIn('insert',c.calls)
    def test_reject_primary_source(self):
        c=FakeClient(source_type='primary')
        with self.assertRaises(RuntimeError):write_pilot(c,[], '535067632','accounts/535067632/dataSources/2',5)
    def test_resource_encoding(self):
        from base64 import urlsafe_b64decode
        p={'contentLanguage':'en','feedLabel':'US','offerId':'shopify_US_123_456'}
        x=resource_id(p); self.assertEqual(urlsafe_b64decode(x+'='*((-len(x))%4)).decode(),'en~US~shopify_US_123_456')


if __name__=='__main__':unittest.main()

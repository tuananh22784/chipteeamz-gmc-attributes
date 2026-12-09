import unittest
from gmc_staff_mpn_sync import staff_code, identity, extract_mpn, build_columns, run, TABS, CACHE_FIELDS

class FakeSheets:
    def __init__(self):
        self.entries={'Pending_Material':[['item_id']+['x']*13,['shopify_US_111_222']+['']*13],
                      'Pending_Color':[['item_id']+['x']*14,['shopify_US_333_444']+['']*14],
                      'Pending_Pattern':[['item_id']+['x']*14,['shopify_US_111_222']+['']*14]}
        self.cache=None;self.outputs={};self.filter_writes=[]
    def call(self, method, url, **kw):
        if url=='?fields=sheets(properties(sheetId,title,hidden))':
            return {'sheets':[{'properties':{'title':k,'sheetId':i}} for i,k in enumerate(self.entries)] + ([{'properties':{'title':'_GMC_MPN_Index','sheetId':99}}] if self.cache else [])}
        if url==':batchUpdate':
            for r in kw['json']['requests']:
                if 'addSheet' in r:
                    self.cache=[CACHE_FIELDS[:]]
                if 'setBasicFilter' in r:self.filter_writes.append(r)
            return {}
        if url.startswith('/values/_GMC_MPN_Index!A1?'):
            self.cache=kw['json']['values'];return {}
        if url=='/values/_GMC_MPN_Index!A1:D100000':return {'values':self.cache}
        if url.endswith(':append?valueInputOption=RAW&insertDataOption=INSERT_ROWS'):
            self.cache.extend(kw['json']['values']);return {}
        if url.startswith('/values/') and url.endswith('!A1:S100000'):
            return {'values':self.entries[url.split('/values/')[1].split('!')[0]]}
        if url=='/values:batchUpdate':
            self.outputs={r['range'].split("'")[1]:r['values'] for r in kw['json']['data']}
            return {}
        if url=='?fields=sheets(properties(sheetId,title,gridProperties(rowCount)),basicFilter,filterViews)':
            return {'sheets':[{'properties':{'title':k,'sheetId':i,'gridProperties':{'rowCount':100}}} for i,k in enumerate(self.entries)]}
        raise AssertionError((method,url))
class FakeMerchant:
    def __init__(self):self.ids=[]
    def product(self,account,info):
        self.ids.append(info['offerId'])
        if info['offerId']=='shopify_US_111_222':return 200,{'productAttributes':{'mpn':'I01_2205'}}
        return 200,{'productAttributes':{'mpn':'230526_01'}}
class Tests(unittest.TestCase):
    def test_code(self):
        self.assertEqual(staff_code('i01ABC'),'I01')
        self.assertEqual(staff_code('230526_01'),'')
        self.assertEqual(staff_code(''),'')
    def test_identity(self):
        self.assertEqual(identity('shopify_US_12_34')['feedLabel'],'US')
        with self.assertRaises(ValueError):identity('bad_id')
    def test_mpn(self):self.assertEqual(extract_mpn({'productAttributes':{'mpn':'A05'}}),'A05')
    def test_sync_and_cache(self):
        s=FakeSheets();m=FakeMerchant()
        result=run(s,m,limit=2)
        self.assertEqual(result['new_lookups'],2)
        self.assertEqual(result['mpn_missing_or_unrecognized'],1)
        self.assertEqual(s.outputs['Pending_Material'],[['MPN','Staff Code'],['I01_2205','I01']])
        self.assertEqual(s.outputs['Pending_Color'],[['MPN','Staff Code'],['230526_01','']])
        self.assertEqual(s.outputs['Pending_Pattern'],[['MPN','Staff Code'],['I01_2205','I01']])
        self.assertEqual(run(s,m,limit=2)['new_lookups'],0)
        self.assertEqual(len(m.ids),2)
if __name__=='__main__':unittest.main()

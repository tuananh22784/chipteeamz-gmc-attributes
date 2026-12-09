import unittest
from gmc_staff_sku_sync import run,fetch_skus,staff_code,SKU_FIELDS
from gmc_staff_mpn_sync import CACHE_FIELDS

class FakeSheets:
    def __init__(self):
        self.tabs={
            'Pending_Material':[['item_id']+['x']*13,['shopify_US_111_222']+['']*13],
            'Pending_Color':[['item_id']+['x']*14,['shopify_US_333_444']+['']*14],
            'Pending_Pattern':[['item_id']+['x']*14,['shopify_US_111_222']+['']*14]}
        self.cache={};self.outputs={};self.filter_updates=[]
    def call(self,method,url,**kw):
        if url=='?fields=sheets(properties(sheetId,title,hidden))':
            return {'sheets':[{'properties':{'title':t,'sheetId':i}} for i,t in enumerate(self.tabs)]+
                    [{'properties':{'title':t,'sheetId':99}} for t in self.cache]}
        if url==':batchUpdate':
            for x in kw['json']['requests']:
                if 'addSheet' in x:
                    self.cache[x['addSheet']['properties']['title']]=[]
                if 'setBasicFilter' in x:self.filter_updates.append(x['setBasicFilter']['filter'])
            return {}
        if url.startswith('/values/') and '!A1?' in url:
            name=url.split('/values/')[1].split('!')[0]
            self.cache[name]=kw['json']['values'];return {}
        if url.startswith('/values/') and '!A1:' in url and not ':append' in url:
            name=url.split('/values/')[1].split('!')[0]
            return {'values':self.cache[name] if name in self.cache else self.tabs[name]}
        if url.endswith(':append?valueInputOption=RAW&insertDataOption=INSERT_ROWS'):
            name=url.split('/values/')[1].split('!')[0]
            self.cache[name].extend(kw['json']['values']);return {}
        if url=='/values:batchUpdate':
            self.outputs={r['range'].split("'")[1]:r['values'] for r in kw['json']['data']}
            for tab,rows in self.outputs.items():
                for index,row in enumerate(rows):
                    old=self.tabs[tab]
                    while len(old)<=index:old.append([])
                    base=14 if tab=='Pending_Material' else 15
                    old[index]=old[index][:base]+row
            return {}
        if url=='?fields=sheets(properties(sheetId,title,gridProperties(rowCount)),basicFilter,filterViews)':
            return {'sheets':[{'properties':{'title':t,'sheetId':i,'gridProperties':{'rowCount':500}}} for i,t in enumerate(self.tabs)]}
        raise AssertionError((method,url))

class Merchant:
    def __init__(self):self.ids=[]
    def product(self,account,info):
        self.ids.append(info['offerId'])
        return 200,{'productAttributes':{'mpn':'A05_FALLBACK'}}

def shopify(query,variables):
    assert 'sku' in query
    vals=[]
    for gid in variables['ids']:
        vid=gid.rsplit('/',1)[-1]
        if vid=='222':vals.append({'legacyResourceId':'222','sku':'I01_SKU','product':{'legacyResourceId':'111'}})
        elif vid=='444':vals.append({'legacyResourceId':'444','sku':'','product':{'legacyResourceId':'333'}})
        else:vals.append(None)
    return {'nodes':vals}

class Tests(unittest.TestCase):
    def test_strict_variant_verification(self):
        r=fetch_skus(['shopify_US_111_222'],lambda q,v:{'nodes':[{'legacyResourceId':'222','sku':'I01','product':{'legacyResourceId':'999'}}]})
        self.assertEqual(r['shopify_US_111_222']['lookup_status'],'NOT_VERIFIED')
    def test_sku_first_fallback_mpn_and_resume(self):
        s=FakeSheets();m=Merchant()
        result=run(s,m,limit=2,mpn_limit=2,shopify_fetch=shopify)
        self.assertEqual(result['new_shopify_lookups'],2)
        self.assertEqual(result['new_mpn_lookups'],1)
        self.assertEqual(m.ids,['shopify_US_333_444'])
        self.assertEqual(s.outputs['Pending_Material'],[['MPN','Staff Code','SKU'],['','I01','I01_SKU']])
        self.assertEqual(s.outputs['Pending_Color'],[['MPN','Staff Code','SKU'],['A05_FALLBACK','A05','']])
        self.assertEqual(s.outputs['Pending_Pattern'],[['MPN','Staff Code','SKU'],['','I01','I01_SKU']])
        self.assertEqual(result['staff_resolved'],2)
        self.assertEqual(run(s,m,limit=2,mpn_limit=2,shopify_fetch=shopify)['new_shopify_lookups'],0)
        self.assertEqual(m.ids,['shopify_US_333_444'])
    def test_preexisting_sku_cache_and_employee_fields_untouched(self):
        s=FakeSheets();m=Merchant()
        run(s,m,limit=2,mpn_limit=2,shopify_fetch=shopify)
        self.assertEqual(s.tabs['Pending_Material'][1][0],'shopify_US_111_222')
        self.assertEqual(s.tabs['Pending_Material'][0][13],'x')

if __name__=='__main__':unittest.main()

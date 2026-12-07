import sys,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from attribute_sheet_sync import ensure_attribute_status_dropdowns,validate

class StatusDropdownTests(unittest.TestCase):
    def fake_sheet(self):
        class S:
            calls=[]
            def call(self,method,url,**kw):
                if method=='GET':return {'sheets':[
                    {'properties':{'sheetId':51,'title':'Pending_Color','gridProperties':{'rowCount':5000}}},
                    {'properties':{'sheetId':52,'title':'Pending_Pattern','gridProperties':{'rowCount':5001}}}]}
                self.calls.append((method,url,kw['json']))
                return {}
        s=S();s.calls=[];return s
    def test_dropdowns_existing_sheets_status_column_only(self):
        sheet=self.fake_sheet();ensure_attribute_status_dropdowns(sheet)
        self.assertEqual(len(sheet.calls),1)
        method,url,payload=sheet.calls[0]
        self.assertEqual((method,url),('POST',':batchUpdate'))
        rules={r['setDataValidation']['range']['sheetId']:r['setDataValidation'] for r in payload['requests']}
        self.assertEqual(set(rules),{51,52})
        for sid,n in [(51,5000),(52,5001)]:
            rule=rules[sid];self.assertEqual(rule['range']['startColumnIndex'],13)
            self.assertEqual(rule['range']['endColumnIndex'],14)
            self.assertEqual(rule['range']['startRowIndex'],1)
            self.assertEqual(rule['range']['endRowIndex'],n)
            self.assertTrue(rule['rule']['strict'])
        def choices(sid):return [v['userEnteredValue'] for v in rules[sid]['rule']['condition']['values']]
        self.assertEqual(choices(51),['PENDING','APPROVE'])
        self.assertEqual(choices(52),['PENDING','APPROVE','NOT_APPLICABLE'])
    def test_missing_sheet_fails_closed(self):
        class Sheet:
            def call(self,*a,**kw):return {'sheets':[]}
        with self.assertRaises(ValueError):ensure_attribute_status_dropdowns(Sheet())
    def test_status_actions_are_accepted_by_ingest_validation(self):
        src={'shopify_product_id':'123','shopify_variant_id':'789'}
        base={'item_id':'shopify_US_123_789','product_id':'123','variant_id':'789','confirmed_value':'Blue','status':'APPROVE'}
        self.assertEqual(validate({**base,'attribute':'COLOR','scope':'ITEM'},src),'VALID')
        self.assertEqual(validate({**base,'attribute':'PATTERN','scope':'PRODUCT'},src),'VALID')
        self.assertEqual(validate({**base,'attribute':'PATTERN','scope':'PRODUCT','status':'NOT_APPLICABLE'},src),'VALID')
        self.assertEqual(validate({**base,'attribute':'COLOR','scope':'ITEM','status':'NOT_APPLICABLE'},src),'NA_NOT_ALLOWED_FOR_COLOR')

if __name__=='__main__':unittest.main()

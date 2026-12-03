import sys, unittest
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from material_sheet_sync import GoogleSheets

class MaterialScopeDropdownTests(unittest.TestCase):
    def test_upgrades_live_sheet_dropdown_only_in_scope_column(self):
        sheet=object.__new__(GoogleSheets)
        requests=[]
        def fake_call(method,url,**kwargs):
            if method=='GET':
                return {'sheets':[{'properties':{'sheetId':42,'title':'Pending_Material',
                       'gridProperties':{'rowCount':5000}}},
                       {'properties':{'sheetId':43,'title':'Pending_Color','gridProperties':{'rowCount':5000}}}]}
            requests.append((method,url,kwargs['json']))
            return {}
        sheet.call=fake_call
        sheet.ensure_material_scope_dropdown()
        self.assertEqual(len(requests),1)
        method,url,payload=requests[0]
        self.assertEqual((method,url),('POST',':batchUpdate'))
        rule=payload['requests'][0]['setDataValidation']
        self.assertEqual(rule['range'],{'sheetId':42,'startRowIndex':1,'endRowIndex':5000,
                         'startColumnIndex':8,'endColumnIndex':9})
        self.assertEqual([x['userEnteredValue'] for x in rule['rule']['condition']['values']],
                         ['ITEM','PRODUCT','STYLE'])
        self.assertTrue(rule['rule']['strict'])
    def test_missing_scope_tab_fails_closed(self):
        sheet=object.__new__(GoogleSheets)
        sheet.call=lambda method,url,**kw: {'sheets':[]}
        with self.assertRaises(ValueError): sheet.ensure_material_scope_dropdown()
    def test_template_has_product_scope_dropdown(self):
        template=(Path(__file__).resolve().parents[1]/'create_template.py').read_text()
        self.assertIn('"ITEM,PRODUCT,STYLE"',template)

if __name__=='__main__':unittest.main()

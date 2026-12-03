import unittest,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from material_style_choices import style_candidates
from material_sheet_sync import GoogleSheets

class StyleChoiceTests(unittest.TestCase):
    def test_exact_verified_variant(self):
        values=style_candidates({'variant_style':'Sleeveless Polo Shirt','product_title':'Blue Golf Shirt'})
        self.assertIn('Sleeveless polo shirt',values)
    def test_no_fabricated_generic_shirt(self):
        self.assertTrue(style_candidates({'product_title':'Custom Shirt For Bowling Team'}))
        self.assertNotIn('Shirt',style_candidates({'product_title':'Custom Shirt For Bowling Team'}))
    def test_title_specific(self):
        self.assertTrue(style_candidates({'product_title':'Women Short Sleeve Polo Shirt Custom Team'}))
    def test_no_material_changes(self):
        self.assertFalse(any('100%' in s for s in style_candidates({'product_title':'Long Sleeve Polo Shirt'})))
    def test_row_validation_uses_j_not_i(self):
        calls=[]
        sheet=object.__new__(GoogleSheets)
        def fake(method,url,**kw):
            if method=='GET':return {'sheets':[{'properties':{'sheetId':42,'title':'Pending_Material','gridProperties':{'rowCount':100}}}]}
            calls.extend(kw['json']['requests']);return {}
        sheet.call=fake
        sheet.ensure_material_style_dropdowns([{'product_title':'Something unrelated'}, {'variant_style':'Sleeveless Polo Shirt'}])
        self.assertEqual(calls[0]['setDataValidation']['range']['startColumnIndex'],9)
        self.assertNotIn('rule',calls[0]['setDataValidation'])
        valid=[x['setDataValidation'] for x in calls[1:]]
        self.assertEqual(len(valid),1)
        self.assertEqual(valid[0]['range']['startRowIndex'],2)
        self.assertFalse(valid[0]['rule']['strict'])
    def test_no_change_to_existing_j_cell_value(self):
        calls=[]
        sheet=object.__new__(GoogleSheets)
        def fake(method,url,**kw):
            if method=='GET':return {'sheets':[{'properties':{'sheetId':1,'title':'Pending_Material','gridProperties':{'rowCount':30}}}]}
            calls.append(kw['json']);return {}
        sheet.call=fake
        sheet.ensure_material_style_dropdowns([{'variant_style':'Sleeveless Polo Shirt','confirmed_style':'Some Staff Entry'}])
        self.assertTrue(all('updateCells' not in str(x) and 'updateValues' not in str(x) for x in calls))

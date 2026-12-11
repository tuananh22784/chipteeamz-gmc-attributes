import csv
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from engine import COLUMNS
from material_sheet_sync import validate_employee_sheet_header, PENDING_FIELDS as MATERIAL
from attribute_sheet_sync import PENDING_FIELDS as ATTRS
from gmc_daily_incremental_scan import run
from material_sheet_sync import build_pending as build_material_pending

class DailyScanAndHeaderTest(unittest.TestCase):
    def test_real_export_headers_three_tabs(self):
        root=Path('/mnt/data')
        mapping={
            'Pending_Material':('GMC Material Employee Review - Pending_Material.csv',MATERIAL),
            'Pending_Color':('GMC Material Employee Review - Pending_Color.csv',ATTRS),
            'Pending_Pattern':('GMC Material Employee Review - Pending_Pattern.csv',ATTRS)}
        for tab,(name,expected) in mapping.items():
            path=root/name
            if path.exists():
                with path.open(encoding='utf-8-sig',newline='') as f:
                    header=next(csv.reader(f))
                self.assertTrue(validate_employee_sheet_header(tab,header,expected))
    def test_non_destructive_header_normalization(self):
        actual=['  '+v+'  ' for v in ATTRS]+['MPN','Staff Code','SKU']
        self.assertTrue(validate_employee_sheet_header('Pending_Pattern',actual,ATTRS))
        self.assertTrue(validate_employee_sheet_header('Pending_Color',actual,ATTRS))
        actual2=MATERIAL+['','MPN','Staff Code','SKU']
        self.assertTrue(validate_employee_sheet_header('Pending_Material',actual2,MATERIAL))
        bad=list(actual)
        bad[13]='confirmed_value'
        with self.assertRaisesRegex(ValueError,'column 14'):
            validate_employee_sheet_header('Pending_Pattern',bad,ATTRS)
    @patch('gmc_daily_incremental_scan.shopify_descriptions')
    @patch('gmc_daily_incremental_scan.merchant_page')
    def test_append_resume_preserves_approval(self, page, enrich):
        page.side_effect=[
            ([{'offerId':'shopify_US_1_10','productAttributes':{'title':'Red shirt','color':'One color'}}],'next'),
            ([{'offerId':'shopify_US_1_10','productAttributes':{'title':'Red shirt','color':'One color'}},
              {'offerId':'shopify_US_2_20','productAttributes':{'title':'Blue shirt'}}],''),
            ([{'offerId':'shopify_US_1_10','productAttributes':{'title':'Red shirt'}}],'again')]
        def fill(items):
            for i in items:
                i['_shopify_status']='SHOPIFY_VERIFIED'
                i['_shopify_product_id']=i['offerId'].split('_')[2]
                i['_shopify_variant_id']=i['offerId'].split('_')[3]
                i['_shopify_title']=i['productAttributes']['title']
        enrich.side_effect=fill
        with tempfile.TemporaryDirectory() as td:
            out=Path(td)
            with (out/'audit.csv').open('w',encoding='utf-8-sig',newline='') as f:
                writer=csv.DictWriter(f,fieldnames=COLUMNS)
                writer.writeheader()
            (out/'checkpoint.json').write_text(json.dumps({'schema':3,'account':'535067632','scanned':0,'completed':True,'page_size':500}))
            first=run(out,'535067632',500,1)
            self.assertEqual(first['new_audit_products'],1)
            second=run(out,'535067632',500,1)
            self.assertEqual(second['new_audit_products'],1)
            self.assertEqual(second['existing_untouched'],1)
            self.assertEqual(json.loads((out/'checkpoint.json').read_text())['scanned'],2)
            with (out/'audit.csv').open(encoding='utf-8-sig',newline='') as f:
                rows=list(csv.DictReader(f))
            self.assertEqual(len(rows),2)
            self.assertEqual(rows[0]['material_decision'],'REVIEW_MISSING_STYLE')
            self.assertEqual(len(build_material_pending(out/'audit.csv')),2)
            self.assertEqual(page.call_args_list[1].args[0],'next')
            self.assertFalse(second['has_next_page'])
            third=run(out,'535067632',500,1)
            self.assertEqual(third['new_audit_products'],0)
            self.assertEqual(page.call_args_list[2].args[0],'')
    @patch('gmc_daily_incremental_scan.shopify_descriptions')
    @patch('gmc_daily_incremental_scan.merchant_page')
    def test_complete_product_never_enters_queue(self, page, enrich):
        page.return_value=([{'offerId':'shopify_US_9_90','contentLanguage':'en','feedLabel':'US',
                            'productAttributes':{'title':'Complete','color':'Red',
                                                 'pattern':'Striped','material':'Cotton'}}], '')
        with tempfile.TemporaryDirectory() as td:
            out=Path(td)
            with (out/'audit.csv').open('w',encoding='utf-8-sig',newline='') as f:
                csv.DictWriter(f,fieldnames=COLUMNS).writeheader()
            (out/'checkpoint.json').write_text(json.dumps({'schema':3,'account':'535067632','scanned':0}))
            summary=run(out,'535067632',500,1)
            self.assertEqual(summary['complete_products_skipped'],1)
            self.assertEqual(summary['new_audit_products'],0)
            enrich.assert_not_called()

    def test_missing_cache_refuses(self):
        with tempfile.TemporaryDirectory() as td:
            with self.assertRaisesRegex(ValueError,'MISSING_AUDIT_CACHE'):
                run(td,'535067632')

if __name__=='__main__': unittest.main()

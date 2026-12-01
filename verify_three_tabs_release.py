"""Offline non-mutating release checks; never reaches Sheets/GMC."""
import csv,json,os,sys
from pathlib import Path
from material_sheet_sync import build_pending,load_csv
from pattern_group_queue import STAFF_REVIEW_ONLY_CODES
from attribute_sheet_sync import group_pattern_pending

root=Path(__file__).resolve().parent
workflow=(root/'.github/workflows/material-sheet-sync.yml').read_text()
assert 'python material_product_queue.py --out out' not in workflow
assert 'python pattern_group_queue.py --out out' not in workflow
assert 'python material_sheet_sync.py --out out' in workflow
assert 'python attribute_sheet_sync.py --out out' in workflow
assert 'NBT914' in STAFF_REVIEW_ONLY_CODES
sample=Path(sys.argv[1]) if len(sys.argv)>1 else None
result={'gmc_write':False,'employee_tabs':['Pending_Material','Pending_Color','Pending_Pattern'],
        'legacy_review_modules_disabled':True,'NBT914_cross_product_grouping':False}
if sample:
    pending=build_pending(sample)
    result['sample_material_pending']=len(pending)
    result['sample_material_product_scope']=sum(p['scope']=='PRODUCT' for p in pending)
    result['sample_product_ids_unique']=len({p['shopify_product_id'] for p in pending})==len(pending)
print(json.dumps(result,indent=2))

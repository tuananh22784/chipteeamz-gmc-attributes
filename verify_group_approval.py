import csv,json,sys,copy
from pathlib import Path
from pattern_group_queue import group_records,process_group_approvals,FIELDS
base=Path('/mnt/data')
source=base/'GMC Material Employee Review - Review_Pattern_Queue.csv'
old=list(csv.DictReader(source.open(encoding='utf-8-sig')))
rows=[]
for g in old:
 for pid,item,title in zip(g['product_ids'].split('|'),g['item_ids'].split('|'),g['example_titles'].split(' || ')):
  if title.startswith(pid+': '):title=title[len(pid)+2:]
  rows.append(dict(attribute='PATTERN',product_id=pid,item_id=item,product_title=title,status='PENDING',suggested_value='',confirmed_value=''))
new=group_records(rows)
assert len(new)==3620 and sum(int(g['product_count']) for g in new)==3741
oldkeys=set(x['group_id'] for x in old);newkeys=set(x['group_id'] for x in new)
assert len(oldkeys)==3627 and len(newkeys)==3620
nbt=next(x for x in new if x['design_code']=='NBT914')
assert int(nbt['product_count'])==8
nbtcheck=dict(nbt,status='APPROVE',confirmed_value='Leopard Print')
byprod={r['product_id']:r for r in rows}
remaining,rule_delta,history_delta,approved=process_group_approvals([nbtcheck],new,byprod,[],[])
assert len(rule_delta)==8 and len(history_delta)==8 and approved==1
assert {r['product_id'] for r in rule_delta}==set(nbt['product_ids'].split('|'))
_,next_rules,next_hist,next_approved=process_group_approvals([nbtcheck],new,byprod,rule_delta,history_delta)
assert len(next_rules)==0 and len(next_hist)==0 and next_approved==1
# don't re-insert already approved groups in live queue; test successful idempotent rule set.
report={
 'source_rows':len(old),'new_rows':len(new),'source_products':3741,
 'additional_review_rows_saved':len(old)-len(new),
 'old_multi_groups':sum(int(g['product_count'])>1 for g in old),
 'new_multi_groups':sum(int(g['product_count'])>1 for g in new),
 'sample_design_code':'NBT914','sample_product_count':8,
 'simulation_approved_group_count':approved,
 'simulation_rules_created':len(rule_delta),
 'simulation_history_rows':len(history_delta),
 'repeat_run_new_rules':len(next_rules),
 'live_google_sheet_modified':False,'gmc_write':False
}
result=base/'gmc_pattern_next_validation';result.mkdir(exist_ok=True)
with (result/'pattern_group_new_queue.csv').open('w',newline='',encoding='utf-8-sig') as f:
 w=csv.DictWriter(f,fieldnames=FIELDS);w.writeheader();w.writerows({k:v for k,v in r.items() if k in FIELDS} for r in new)
with (result/'new_group_ids.csv').open('w',newline='',encoding='utf-8-sig') as f:
 w=csv.writer(f);w.writerow(['group_id','design_code','product_count','product_ids','example_titles'])
 for r in new:
  if r['group_id'] not in oldkeys:w.writerow([r[k] for k in ['group_id','design_code','product_count','product_ids','example_titles']])
with (result/'simulation_product_rules.csv').open('w',newline='',encoding='utf-8-sig') as f:
 w=csv.DictWriter(f,fieldnames=rule_delta[0].keys());w.writeheader();w.writerows(rule_delta)
(result/'simulation_summary.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
print(json.dumps(report,indent=2))

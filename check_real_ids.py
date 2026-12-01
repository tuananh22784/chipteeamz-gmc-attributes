import csv,collections,json,re
from pathlib import Path
from pattern_group_queue import canonical_pattern_product_id,group_records
src=Path('/mnt/data/audit(20261128-103953).csv')
with src.open(encoding='utf-8-sig',newline='') as f:rows=list(csv.DictReader(f))
seen=set();verified=[];invalid=[];by_product=collections.defaultdict(list)
for r in rows:
    if r['id'] in seen:raise ValueError('DUPLICATE_ITEM_ID')
    seen.add(r['id'])
    if r['shopify_status']!='SHOPIFY_VERIFIED':
        invalid.append({'item_id':r['id'],'reason':'SHOPIFY_UNVERIFIED'})
        continue
    p={'item_id':r['id'],'product_id':r['shopify_product_id'],'variant_id':r['shopify_variant_id'],'attribute':'PATTERN'}
    try:
        canonical_pattern_product_id(p)
    except Exception as e:
        invalid.append({'item_id':r['id'],'reason':str(e)})
        continue
    verified.append(r)
    if not r['approved_pattern']:
        by_product[r['shopify_product_id']].append(r)
item_ids=sum(len(x) for x in by_product.values())
variants_merged=sum(len(x)-1 for x in by_product.values())
pending=[]
for k,v in by_product.items():
    r=v[0]
    pending.append({'item_id':r['id'],'product_id':k,'variant_id':r['shopify_variant_id'],
                    'attribute':'PATTERN','product_title':r['title'],'suggested_value':r['proposed_pattern'], 'status':'PENDING'})
groups=group_records(pending)
metrics={'sample':'audit(20261128-103953).csv','total_items':len(rows),'verified_id_format':len(verified),
    'excluded_unverified_or_invalid':len(invalid),'missing_pattern_items_on_sample':item_ids,
    'unique_product_ids_missing_pattern':len(by_product),'duplicate_variants_saved':variants_merged,
    'review_groups_after_safe_cross_product_grouping':len(groups),
    'additional_grouping_savings':len(by_product)-len(groups),
    'total_review_rows_saved_vs_items':item_ids-len(groups),
    'gmc_write':False}
out=Path('/mnt/data/gmc_product_id_patch/product_id_validation.json');out.write_text(json.dumps(metrics,indent=2,ensure_ascii=False))
with Path('/mnt/data/gmc_product_id_patch/product_id_examples.csv').open('w',encoding='utf-8-sig',newline='') as f:
    w=csv.DictWriter(f,fieldnames=['gmc_item_id','shopify_product_id','shopify_variant_id','pattern_pending','validation'])
    w.writeheader()
    for r in rows[:30]:
        w.writerow({'gmc_item_id':r['id'],'shopify_product_id':r['shopify_product_id'],'shopify_variant_id':r['shopify_variant_id'],'pattern_pending':not bool(r['approved_pattern']),'validation':('VERIFIED' if r in verified else 'EXCLUDED')})
print(json.dumps(metrics,indent=2))

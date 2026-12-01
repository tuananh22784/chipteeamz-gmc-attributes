"""Read-only checks of exported employee Material Product review and run summary.

No API calls, writes only an optional local JSON report. Cannot prove actual
Shopify fabric equality or live Google Sheets transactional correctness.
"""
from __future__ import annotations
import argparse,csv,json,re
from pathlib import Path
from collections import Counter
from material_product_queue import ID_RE,FIELDS

def validate(summary_path,queue_path):
    summary=json.loads(Path(summary_path).read_text(encoding='utf-8-sig'))
    with open(queue_path,encoding='utf-8-sig',newline='') as f:
        reader=csv.DictReader(f)
        if reader.fieldnames!=FIELDS:
            raise ValueError('REVIEW_MATERIAL_HEADERS_CHANGED')
        rows=list(reader)
    issues=[];ids=[];gid=[];product_count=0
    for line,r in enumerate(rows,start=2):
        gid.append(r['group_id'])
        members=r['item_ids'].split('|')
        try:count=int(r['variant_count'])
        except ValueError:count=-1
        if count!=len(members) or count<2 or len(set(members))!=len(members):
            issues.append(f'LINE_{line}:MEMBERSHIP_COUNT_MISMATCH')
        for item in members:
            m=ID_RE.fullmatch(item)
            if not m or m.group(1)!=r['shopify_product_id']:
                issues.append(f'LINE_{line}:PRODUCT_VARIANT_ID_MISMATCH')
        ids.extend(members);product_count+=count
        if r['status'].strip().upper()=='APPROVE':
            issues.append(f'LINE_{line}:LIVE_APPROVAL_REQUIRES_SMOKE_TEST')
        if r['status'].strip().upper() not in ('','PENDING','APPROVE','REVIEW_BLOCKED','STALE_REVIEW'):
            issues.append(f'LINE_{line}:UNKNOWN_REVIEW_STATUS')
    if len(gid)!=len(set(gid)):issues.append('DUPLICATE_GROUP_ID')
    if len(ids)!=len(set(ids)):issues.append('DUPLICATE_VARIANT_ACROSS_GROUPS')
    if len(rows)!=summary.get('pending_group_review_after'):
        issues.append('SUMMARY_GROUP_COUNT_MISMATCH')
    if summary.get('candidate_groups')!=summary.get('pending_group_review_after') and summary.get('approved_groups')==0:
        issues.append('GROUP_COUNT_EXPECTATION_CHANGED')
    if product_count!=summary.get('candidate_variant_rows') and summary.get('approved_groups')==0:
        issues.append('SUMMARY_VARIANT_COUNT_MISMATCH')
    if summary.get('gmc_write') is not False:issues.append('GMC_WRITE_NOT_DISABLED')
    if summary.get('new_item_rules',0) or summary.get('approved_groups',0):
        issues.append('APPROVAL_ALREADY_RECORDED_MANUAL_CHECK_REQUIRED')
    return {'review_rows':len(rows),'distinct_product_ids':len({r['shopify_product_id'] for r in rows}),
        'listed_variant_ids':len(ids),'pending_material_before':summary.get('pending_material_before'),
        'already_approved_groups':summary.get('approved_groups'),
        'gmc_write':summary.get('gmc_write'),
        'structural_check_passed':not issues,'issues':issues,
        'limitations':['Cannot establish whether variants really share the same fabric.',
                       'Cannot certify actual Sheet write/retry behavior without a controlled live smoke test.',
                       'Does not evaluate all unapproved Material items outside Pending_Material.']}

def main():
    p=argparse.ArgumentParser();p.add_argument('--summary',required=True);p.add_argument('--queue',required=True);p.add_argument('--output')
    args=p.parse_args();report=validate(args.summary,args.queue)
    if args.output:Path(args.output).write_text(json.dumps(report,indent=2,ensure_ascii=False),encoding='utf-8')
    print(json.dumps(report,indent=2,ensure_ascii=False))
    if not report['structural_check_passed']:raise SystemExit(2)
if __name__=='__main__':main()

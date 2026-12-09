"""Idempotent, bounded daily approval -> Merchant API -> verification pipeline.

Reads staff-approved persistent rules, NEVER pending sheet cells for authorization.
Keeps a persistent per-offer/attribute journal in GMC_Write_Ledger.
Existing Pending sheets are reconciled by upstream synchronizers; this program
never deletes a staff row or edits Shopify/Simprosys primary feed.
"""
from __future__ import annotations
import argparse
import csv
import json
import os
import re
import time
from datetime import datetime, timezone, timedelta
from pathlib import Path
from collections import Counter

from gmc_supplemental_writer import (ACCOUNT_DEFAULT, MerchantClient, build_staff_plan,
                                     rows_csv, ID_RE, FIELDS)

TAB='GMC_Write_Ledger'
COLS=['product_id','attribute','expected','status','observed','attempts',
      'last_write_utc','last_checked_utc','http_status','error_detail','rule_keys']
SOURCE_RE=re.compile(r'^accounts/(\d+)/dataSources/(\d+)$')
MAX_ATTEMPTS=3

def utcnow():return datetime.now(timezone.utc).isoformat(timespec='seconds')

def parse_time(value):
    try:return datetime.fromisoformat(str(value).replace('Z','+00:00'))
    except (TypeError,ValueError):return None

def load_plan(out):
    plan=build_staff_plan(rows_csv(out/'audit.csv'),rows_csv(out/'sheet_approved_attribute_rules.csv'),
                          rows_csv(out/'sheet_approved_rules.csv'))
    # A reviewed change must correspond to the verified Shopify item in the audit.
    audit={r['id']:r for r in rows_csv(out/'audit.csv')}
    for p in plan:
        r=audit[p['id']]
        if r.get('shopify_status')!='SHOPIFY_VERIFIED':
            raise ValueError('Unverified Shopify item in approved plan: '+p['id'])
    return plan

def tasks(plan):
    result={}
    for p in plan:
        for attr,value in p['productAttributes'].items():
            key=(p['id'],attr)
            if key in result:raise ValueError('Duplicate approved attribute')
            rule_keys=p['rule_keys'].get(attr.upper(),[])
            if not rule_keys:raise ValueError('Missing rule provenance for '+str(key))
            result[key]={'product':p,'value':str(value),'rule_keys':'|'.join(sorted(set(rule_keys)))}
    return result

def ledger_map(rows):
    ledger={}
    for r in rows:
        key=(r.get('product_id',''),r.get('attribute',''))
        if key in ledger:raise ValueError('Duplicate GMC_Write_Ledger key: '+str(key))
        if key[0] and key[1]:ledger[key]=dict(r)
    return ledger

def validate_target(account,source,client):
    if account != ACCOUNT_DEFAULT:raise ValueError('Unexpected GMC account')
    m=SOURCE_RE.fullmatch(source)
    if not m or m.group(1)!=account:raise ValueError('Supplemental source/account mismatch')
    status,conf=client.source(source)
    if status!=200 or conf.get('input')!='API' or 'supplementalProductDataSource' not in conf:
        raise ValueError('Source is not a valid API supplemental product source')


def prep(existing,work):
    result=ledger_map(existing)
    for key,item in work.items():
        old=result.get(key)
        if old is not None and (old['expected']!=item['value'] or old.get('rule_keys','')!=item['rule_keys']):
            # Explicit stop: a changed approval must not rewrite prior audit history silently.
            raise ValueError('Approved value/provenance changed; review ledger first: '+str(key))
        if old is None:
            result[key]={'product_id':key[0],'attribute':key[1],'expected':item['value'],
                'status':'NEW','observed':'','attempts':'0','last_write_utc':'',
                'last_checked_utc':'','http_status':'','error_detail':'',
                'rule_keys':item['rule_keys']}
    return result


def next_tasks(work,ledger,limit):
    # Existing pending input before new approvals, deterministic across restarts.
    eligible=[]
    for key,item in work.items():
        row=ledger[key];state=row['status']
        if state in ('VERIFIED','BLOCKED'):continue
        tries=int(row.get('attempts') or 0)
        if state=='INPUT_ACCEPTED':
            # Verify on next daily run. Do not rewrite immediately while Google processes.
            eligible.append((0,key,item));continue
        if tries>=MAX_ATTEMPTS:
            continue
        eligible.append((1 if state=='NEW' else 2,key,item))
    return [(key,item) for _,key,item in sorted(eligible,key=lambda x:(x[0],x[1]))[:limit]]


def call_with_retry(fn, retries=3, sleep=time.sleep):
    for attempt in range(retries):
        code,payload=fn()
        if code not in (429,500,502,503,504):return code,payload
        if attempt+1<retries:sleep(min(30,2**attempt * 5))
    return code,payload


def run_batch(client,work,ledger,limit,account,source,now=utcnow,sleep=time.sleep):
    selected=next_tasks(work,ledger,limit)
    result=[]
    for key,item in selected:
        row=ledger[key]
        p=item['product'];attr=key[1];wanted=item['value']
        status,processed=call_with_retry(lambda:client.product(account,p),sleep=sleep)
        observed=(processed.get('productAttributes') or {}).get(attr) if status==200 else None
        row['observed']='' if observed is None else str(observed)
        row['http_status']=str(status);row['last_checked_utc']=now()
        if status!=200 or processed.get('offerId')!=p['offerId']:
            # A missing primary product is permanent; an API outage is retryable.
            row['status']='BLOCKED' if status in (200,404) else 'READ_RETRY'
            row['error_detail']='Primary product unavailable or ID mismatch' if row['status']=='BLOCKED' else 'GMC read failed'
        elif observed==wanted:
            row['status']='VERIFIED';row['error_detail']=''
        elif row['status']=='INPUT_ACCEPTED' and (parse_time(row.get('last_write_utc')) or datetime.min.replace(tzinfo=timezone.utc)) > datetime.now(timezone.utc)-timedelta(hours=12):
            row['status']='INPUT_ACCEPTED';row['error_detail']='Waiting for processed product'
        elif int(row.get('attempts') or 0)>=MAX_ATTEMPTS:
            row['status']='BLOCKED';row['error_detail']='GMC processed mismatch after retry limit'
        else:
            # Isolated attribute update: do not write unrelated approved attrs again.
            single={**p,'productAttributes':{attr:wanted}}
            code,reply=call_with_retry(lambda:client.patch(account,source,single),sleep=sleep)
            if code==404:
                code,reply=call_with_retry(lambda:client.insert(account,source,single),sleep=sleep)
            row['attempts']=str(int(row.get('attempts') or 0)+1)
            row['http_status']=str(code)
            if code in (200,201):
                row['status']='INPUT_ACCEPTED';row['last_write_utc']=now();row['error_detail']=''
            else:
                row['status']='WRITE_RETRY' if code in (429,500,502,503,504) else 'BLOCKED'
                row['error_detail']=str(reply.get('error',reply))[:400]
        result.append({'id':key[0],'attribute':attr,'expected':wanted,'observed':row['observed'],
                       'status':row['status'],'http_status':row['http_status'],'attempts':row['attempts']})
    return result

class SafeSheets:
    def __init__(self,spreadsheet_id):
        from material_sheet_sync import GoogleSheets
        self.raw=GoogleSheets(spreadsheet_id)
    def call(self,method,url,**kw):
        for retry in range(4):
            try:return self.raw.call(method,url,**kw)
            except RuntimeError as e:
                if not any(('Sheets API '+str(code)+':') in str(e) for code in (429,500,502,503,504)) or retry==3:raise
                time.sleep(12*(retry+1))

def ensure_ledger(sheet):
    meta=sheet.call('GET','?fields=sheets(properties(sheetId,title,gridProperties(rowCount)))')
    entries={p['title']:p for x in meta.get('sheets',[]) for p in [x['properties']]}
    if TAB not in entries:
        reply=sheet.call('POST',':batchUpdate',json={'requests':[{'addSheet':{'properties':{
            'title':TAB,'hidden':True,'gridProperties':{'rowCount':1000,'columnCount':len(COLS),'frozenRowCount':1}}}}]})
        sid=reply['replies'][0]['addSheet']['properties']['sheetId']
        sheet.call('PUT','/values/'+TAB+'!A1?valueInputOption=RAW',json={'values':[COLS]})
        return sid,1000
    return entries[TAB]['sheetId'],int(entries[TAB].get('gridProperties',{}).get('rowCount',1000))

def read_ledger(sheet):
    values=sheet.call('GET','/values/'+TAB+'!A1:K100000').get('values',[])
    if not values:return []
    if values[0]!=COLS:raise ValueError('GMC_Write_Ledger headers changed; stopping')
    return [dict(zip(COLS,v+['']*(len(COLS)-len(v)))) for v in values[1:] if any(v)]

def save_ledger(sheet,ledger,sid,capacity):
    rows=[COLS]+[[str(entry.get(col,'')) for col in COLS] for _,entry in sorted(ledger.items())]
    if len(rows)>capacity:
        sheet.call('POST',':batchUpdate',json={'requests':[{'updateSheetProperties':{
            'properties':{'sheetId':sid,'gridProperties':{'rowCount':len(rows)+250}},
            'fields':'gridProperties.rowCount'}}]})
    sheet.call('PUT','/values/'+TAB+'!A1?valueInputOption=RAW',json={'values':rows})

def sync_errors(sheet,ledger,verified_keys):
    from gmc_verification_errors import sync,FIELDS as ERROR_FIELDS
    now=utcnow();issues=[]
    for (pid,attr),row in ledger.items():
        if row['status'] not in ('BLOCKED','READ_RETRY','WRITE_RETRY'):continue
        issues.append({'product_id':pid,'attribute':attr,'expected':row['expected'],
            'observed':row['observed'],'status':row['status'],'http_status':row['http_status'],
            'error_detail':row['error_detail'],'first_seen_utc':now,'last_checked_utc':now,
            'github_run_id':os.getenv('GITHUB_RUN_ID',''),'resolution':'OPEN','staff_note':''})
    return sync(sheet,issues,set(verified_keys))

def execute(out,account,source,limit,dry_run=False,client=None,sheet=None):
    out=Path(out);out.mkdir(parents=True,exist_ok=True)
    plan=load_plan(out);work=tasks(plan)
    if sheet is None:
        sheet_id=os.environ.get('MATERIAL_SHEET_ID','')
        if not sheet_id:raise ValueError('MATERIAL_SHEET_ID missing')
        sheet=SafeSheets(sheet_id)
    sid,capacity=ensure_ledger(sheet)
    original=read_ledger(sheet)
    ledger=prep(original,work)
    if client is None:client=MerchantClient.authorized()
    validate_target(account,source,client)
    if dry_run:
        summary={'mode':'DRY_RUN','approved_attributes':len(work),'would_process':len(next_tasks(work,ledger,limit)),
                 'gmc_write':False,'ledger_write':False}
    else:
        results=run_batch(client,work,ledger,limit,account,source)
        # Journal first. Every write to GMC is idempotent; on interrupted execution
        # the next run checks the processed product before retrying.
        save_ledger(sheet,ledger,sid,capacity)
        (out/'gmc_auto_results.json').write_text(json.dumps(results,indent=2),encoding='utf-8')
        err_updated=sync_errors(sheet,ledger,[k for k,r in ledger.items() if r['status']=='VERIFIED'])
        active=[ledger[k] for k in work]
        stats=Counter(r['status'] for r in active)
        summary={'mode':'AUTO_WRITE_VERIFY','approved_attributes':len(work),'attempted':len(results),
            'verified':stats['VERIFIED'],'input_accepted':stats['INPUT_ACCEPTED'],
            'blocked':stats['BLOCKED'],'pending_new':stats['NEW'],
            'pending_retry':stats['WRITE_RETRY']+stats['READ_RETRY'],
            'error_tab_rows':len(err_updated),'gmc_write_enabled':True}
    (out/'gmc_auto_summary.json').write_text(json.dumps(summary,indent=2),encoding='utf-8')
    return summary

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument('--out',default='out');ap.add_argument('--account',default=ACCOUNT_DEFAULT)
    ap.add_argument('--source',default=os.getenv('GMC_SUPPLEMENTAL_DATASOURCE',''))
    ap.add_argument('--limit',type=int,default=25)
    ap.add_argument('--write',action='store_true')
    args=ap.parse_args()
    if not 1<=args.limit<=50:ap.error('limit 1-50 only')
    if not args.write:ap.error('Scheduled job must explicitly use --write; dry-run is not enabled for production sheet changes')
    s=execute(args.out,args.account,args.source,args.limit)
    print(json.dumps(s,indent=2))
    if s['blocked'] or s['pending_retry']:raise SystemExit('Verification/writes require attention; see GMC_Verification_Errors')

if __name__=='__main__':main()

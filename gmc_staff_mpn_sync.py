"""Read-only GMC MPN lookup and staff filtering for three existing employee queues.

Never modifies existing A:N/A:O queue fields or staff decisions. Uses a persistent
ID-keyed cache in Google Sheets so row moves cannot misassign MPNs.
"""
from __future__ import annotations
import argparse, csv, json, os, re, time
from pathlib import Path
from gmc_supplemental_writer import MerchantClient
from material_sheet_sync import GoogleSheets

ACCOUNT = '535067632'
CACHE = '_GMC_MPN_Index'
CACHE_FIELDS = ['item_id','mpn','staff_code','lookup_status']
TABS = {'Pending_Material':('O','P',14), 'Pending_Color':('P','Q',15), 'Pending_Pattern':('P','Q',15)}
ID_RE = re.compile(r'^shopify_([A-Za-z]{2})_(\d+)_(\d+)$')
CODE_RE = re.compile(r'^[A-Za-z][0-9]{2}$')

def staff_code(mpn):
    """Never manufacture a staff code for a missing or unrecognized MPN."""
    prefix = str(mpn or '').strip()[:3].upper()
    return prefix if CODE_RE.fullmatch(prefix) else ''

def identity(item_id):
    m = ID_RE.fullmatch(str(item_id or ''))
    if not m:
        raise ValueError('Unrecognized GMC offer ID: '+str(item_id))
    return {'offerId':item_id,'contentLanguage':'en','feedLabel':m.group(1).upper()}

def extract_mpn(product):
    return str((product.get('productAttributes') or {}).get('mpn') or '').strip()

def ensure_cache(sheet):
    meta=sheet.call('GET','?fields=sheets(properties(sheetId,title,hidden))')
    found=[p['properties'] for p in meta.get('sheets',[]) if p['properties']['title']==CACHE]
    if len(found)>1:raise ValueError('Duplicate MPN cache sheet')
    if not found:
        sheet.call('POST',':batchUpdate',json={'requests':[{'addSheet':{'properties':{'title':CACHE,'hidden':True}}}]})
        sheet.call('PUT',f'/values/{CACHE}!A1?valueInputOption=RAW',json={'values':[CACHE_FIELDS]})

def read_cache(sheet):
    rows=sheet.call('GET',f'/values/{CACHE}!A1:D100000').get('values',[])
    if not rows or rows[0]!=CACHE_FIELDS:raise ValueError('MPN cache header mismatch; refusing overwrite')
    result={}
    for row in rows[1:]:
        if not row or not row[0]:continue
        if row[0] in result:raise ValueError('Duplicate MPN cache id: '+row[0])
        result[row[0]]=dict(zip(CACHE_FIELDS,row+['']*(len(CACHE_FIELDS)-len(row))))
    return result

def fetch_mpn(client,account,item_id):
    status,payload=client.product(account,identity(item_id))
    if status==200:
        value=extract_mpn(payload)
        return {'item_id':item_id,'mpn':value,'staff_code':staff_code(value),
                'lookup_status':'FOUND' if value else 'MPN_EMPTY'}
    if status==404:
        return {'item_id':item_id,'mpn':'','staff_code':'','lookup_status':'NOT_FOUND'}
    raise RuntimeError('GMC MPN read HTTP '+str(status)+' for '+item_id+' '+str(payload)[:160])

def read_pending(sheet,tab,base_len):
    # Always get whole rows and retain existing column widths; never rewrite staff data.
    data=sheet.call('GET',f'/values/{tab}!A1:S100000').get('values',[])
    if not data or len(data[0])<base_len or data[0][0] not in ('item_id',):
        raise ValueError('Unexpected pending schema '+tab)
    headers=data[0];start=base_len
    expected=['MPN','Staff Code']
    current=(headers[start:start+2]+['',''])[:2]
    if current not in (['',''],expected):
        raise ValueError('Nonempty columns would be overwritten '+tab+': '+str(current))
    physical=data[1:]
    populated=[i for i,r in enumerate(physical) if r and str(r[0]).strip()]
    if populated and populated != list(range(populated[-1]+1)):
        raise ValueError('Blank row inside pending table '+tab+'; refusing MPN row misalignment')
    rows=physical[:populated[-1]+1] if populated else []
    keys=[str(r[0]).strip() for r in rows]
    if len(keys)!=len(set(keys)):raise ValueError('Duplicate pending IDs in '+tab)
    return keys

def build_columns(keys,cache):
    return [['MPN','Staff Code']]+[[cache[k]['mpn'],cache[k]['staff_code']] if k in cache else ['',''] for k in keys]

def run(sheet,client,account=ACCOUNT,limit=300):
    if account!=ACCOUNT:raise ValueError('Wrong GMC account')
    ensure_cache(sheet)
    snapshot={t:read_pending(sheet,t,n) for t,(_,_,n) in TABS.items()}
    ordered=list(dict.fromkeys(k for keys in snapshot.values() for k in keys))
    cache=read_cache(sheet)
    fresh=[];errors=[]
    for item_id in ordered:
        if item_id in cache or len(fresh)>=limit:continue
        try:
            info=fetch_mpn(client,account,item_id)
            fresh.append(info)
        except Exception as exc:
            errors.append({'item_id':item_id,'error':str(exc)[:250]})
            # No cache entry: retry on next scheduled run.
    if fresh:
        sheet.call('POST',f'/values/{CACHE}!A1:append?valueInputOption=RAW&insertDataOption=INSERT_ROWS',
                   json={'values':[[r.get(f,'') for f in CACHE_FIELDS] for r in fresh]})
        cache.update({r['item_id']:r for r in fresh})
    # Verify no staff queue changed while remote GMC requests were running.
    for t,(_,_,n) in TABS.items():
        if read_pending(sheet,t,n)!=snapshot[t]:
            raise RuntimeError('CONCURRENT_PENDING_CHANGE '+t+'; retry to avoid wrong row MPN')
    values=[]
    for tab,(a,b,_) in TABS.items():
        rows=build_columns(snapshot[tab],cache)
        values.append({'range':f"'{tab}'!{a}1:{b}{len(rows)}",'values':rows})
    sheet.call('POST','/values:batchUpdate',json={'valueInputOption':'RAW','data':values})
    # Add filter only if no filter/filter views already configured. This does not
    # select a staff code automatically: each employee uses header drop-down.
    metadata=sheet.call('GET','?fields=sheets(properties(sheetId,title,gridProperties(rowCount)),basicFilter,filterViews)')
    req=[]
    for entry in metadata.get('sheets',[]):
        p=entry['properties']; title=p['title']
        if title in TABS and not entry.get('basicFilter') and not entry.get('filterViews'):
            req.append({'setBasicFilter':{'filter':{'range':{'sheetId':p['sheetId'],
                    'startRowIndex':0,'endRowIndex':int(p.get('gridProperties',{}).get('rowCount',1000)),
                    'startColumnIndex':0,'endColumnIndex':TABS[title][2]+2}}}})
    if req:sheet.call('POST',':batchUpdate',json={'requests':req})
    return {'account':account,'mpn_source':'GMC processed productAttributes.mpn',
            'pending_unique':len(ordered),'new_lookups':len(fresh),'cached_total':len(cache),
            'staff_codes':sorted({r['staff_code'] for r in cache.values() if r['staff_code']}),
            'mpn_missing_or_unrecognized':sum(not cache[k]['staff_code'] for k in ordered if k in cache),
            'unresolved':len([k for k in ordered if k not in cache]),'errors':errors,
            'tabs':{t:len(v) for t,v in snapshot.items()},'gmc_write':False}

def main():
    p=argparse.ArgumentParser()
    p.add_argument('--out',default='out');p.add_argument('--limit',type=int,default=300)
    args=p.parse_args()
    if args.limit<1 or args.limit>500:raise ValueError('MPN read limit must be 1..500')
    sheet=GoogleSheets(os.environ['MATERIAL_SHEET_ID'])
    report=run(sheet,MerchantClient.authorized(),os.environ.get('GMC_ACCOUNT_ID',ACCOUNT),args.limit)
    Path(args.out).mkdir(parents=True,exist_ok=True)
    Path(args.out,'staff_mpn_sync_summary.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
    print(json.dumps(report,indent=2))

if __name__=='__main__':main()

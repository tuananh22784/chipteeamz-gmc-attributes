"""SKU-first employee filter for existing pending Sheets, MPN fallback.

Read-only to Shopify and Merchant Center. Only writes O:Q/P:R in employee
queues; existing approval fields and persistent MPN cache are untouched.
"""
from __future__ import annotations
import argparse, json, os, re, time
from pathlib import Path
from live import shopify_graphql
from material_sheet_sync import GoogleSheets
from gmc_supplemental_writer import MerchantClient
from gmc_staff_mpn_sync import (ACCOUNT, TABS, CACHE, CACHE_FIELDS, staff_code,
                                identity, fetch_mpn, read_pending, ensure_cache, read_cache)

SKU_CACHE='_Shopify_SKU_Index'
SKU_FIELDS=['item_id','sku','lookup_status']
ID_RX=re.compile(r'^shopify_[A-Za-z]{2}_(\d+)_(\d+)$')

class QuotaSafeSheets:
    """Retry Sheets quota 429 after a full minute; never hide other failures.

    429 indicates a rejected operation, so retrying the same request is safe.
    All writes use RAW and stable row blocks; no automatic retry for 5xx.
    """
    def __init__(self, sheet, sleep=time.sleep, max_retries=3):
        self.sheet = sheet
        self.sleep = sleep
        self.max_retries = max_retries

    def call(self, method, url, **kwargs):
        for attempt in range(self.max_retries + 1):
            try:
                return self.sheet.call(method, url, **kwargs)
            except RuntimeError as exc:
                msg = str(exc)
                is_quota = ('Sheets API 429:' in msg and
                            ('RESOURCE_EXHAUSTED' in msg or 'Quota exceeded' in msg or '"code": 429' in msg))
                if not is_quota or attempt == self.max_retries:
                    raise
                self.sleep(65 * (attempt + 1))

QUERY='''query($ids:[ID!]!){nodes(ids:$ids){... on ProductVariant {
  __typename legacyResourceId sku product { legacyResourceId }
}}}'''

def ensure_sku_cache(sheet):
    meta=sheet.call('GET','?fields=sheets(properties(sheetId,title,hidden))')
    tabs=[p['properties']['title'] for p in meta.get('sheets',[])]
    if SKU_CACHE not in tabs:
        sheet.call('POST',':batchUpdate',json={'requests':[{'addSheet':{'properties':{'title':SKU_CACHE,'hidden':True}}}]})
        sheet.call('PUT',f'/values/{SKU_CACHE}!A1?valueInputOption=RAW',json={'values':[SKU_FIELDS]})

def read_sku_cache(sheet):
    data=sheet.call('GET',f'/values/{SKU_CACHE}!A1:C100000').get('values',[])
    if not data or data[0]!=SKU_FIELDS:raise ValueError('SKU cache schema mismatch')
    out={}
    for r in data[1:]:
        if not r or not r[0]:continue
        if r[0] in out:raise ValueError('Duplicate SKU cache key: '+r[0])
        out[r[0]]=dict(zip(SKU_FIELDS,r+['']*(len(SKU_FIELDS)-len(r))))
    return out

def fetch_skus(item_ids,fetch=shopify_graphql):
    """One GraphQL request per <=40 variants; verify exact parent product."""
    mapping={}
    for key in item_ids:
        m=ID_RX.fullmatch(key)
        if not m:
            mapping[key]={'item_id':key,'sku':'','lookup_status':'INVALID_ITEM_ID'}
        else:
            mapping[key]={'item_id':key,'sku':'','lookup_status':'NOT_VERIFIED'}
    pending=[(k,*ID_RX.fullmatch(k).groups()) for k in item_ids if ID_RX.fullmatch(k)]
    for i in range(0,len(pending),40):
        chunk=pending[i:i+40]
        ids=['gid://shopify/ProductVariant/'+vid for _,_,vid in chunk]
        response=fetch(QUERY,{'ids':ids})
        nodes=response.get('nodes',[])
        if len(nodes)!=len(chunk):raise RuntimeError('Unexpected Shopify nodes response count')
        for (key,pid,vid),node in zip(chunk,nodes):
            if not node or str(node.get('legacyResourceId',''))!=vid or str((node.get('product') or {}).get('legacyResourceId',''))!=pid:
                continue
            sku=str(node.get('sku') or '').strip()
            mapping[key]={'item_id':key,'sku':sku,'lookup_status':'FOUND' if sku else 'SKU_EMPTY'}
    return mapping

def read_queue(sheet,tab,first,second,base):
    rows=sheet.call('GET',f'/values/{tab}!A1:U100000').get('values',[])
    # Sheets values.get trims trailing empty cells. Material has only 13 source
    # columns (A:M), while our enrichment starts at O, leaving N unused.
    # A short header is therefore normal; never interpret it as a schema error.
    if not rows or not rows[0] or rows[0][0]!='item_id':
        raise ValueError('Unexpected employee queue schema '+tab)
    headers=rows[0]
    # The original employee columns MUST remain fixed in the same positions.
    expected=['MPN','Staff Code','SKU']
    current=(headers[base:base+3]+['','',''])[:3]
    if current not in (['','',''],['MPN','Staff Code',''],expected):
        raise ValueError('Refusing to overwrite existing columns '+tab+': '+repr(current))
    # Defend against data below an absent/truncated header. Repeated syncs may
    # update only values previously generated for the same item ID.
    allowed = {'MPN', 'Staff Code', 'SKU', ''}
    if any(v and v not in allowed for v in current):
        raise ValueError('Unexpected enrichment column headings '+tab)
    items=[str(row[0]).strip() for row in rows[1:] if row and str(row[0]).strip()]
    if len(items)!=len(set(items)):raise ValueError('Duplicate queued item ID '+tab)
    # The queue itself is contiguous, otherwise writing an aligned block is unsafe.
    physical=rows[1:]
    positions=[i for i,row in enumerate(physical) if row and str(row[0]).strip()]
    if positions and positions!=list(range(positions[-1]+1)):
        raise ValueError('Blank row inside queue '+tab)
    return items

def fair_order(queues):
    """Round-robin across all three tabs, deduplicating by full item ID.

    This avoids starving Pattern when Color and Material appear first.
    """
    tab_lists = [iter(v) for v in queues.values()]
    result, seen = [], set()
    while tab_lists:
        active = []
        for it in tab_lists:
            try:
                key = next(it)
            except StopIteration:
                continue
            active.append(it)
            if key not in seen:
                result.append(key)
                seen.add(key)
        tab_lists = active
    return result


def run(sheet,merchant,account=ACCOUNT,limit=300,mpn_limit=100,shopify_fetch=shopify_graphql):
    if account!=ACCOUNT:raise ValueError('Unexpected merchant account')
    if not (1<=limit<=500 and 0<=mpn_limit<=500):raise ValueError('Invalid lookup limits')
    ensure_sku_cache(sheet)
    # Existing MPN cache remains compatible with V3.8.2, used for fallback only.
    ensure_cache(sheet)
    before={t:read_queue(sheet,t,a,b,n) for t,(a,b,n) in TABS.items()}
    ordered=fair_order(before)
    sku_cache=read_sku_cache(sheet)
    mpn_cache=read_cache(sheet)
    missing=[x for x in ordered if x not in sku_cache][:limit]
    fetch_errors=[]
    new_sku=[]
    for i in range(0,len(missing),40):
        batch=missing[i:i+40]
        try:
            found=fetch_skus(batch,shopify_fetch)
            for key in batch:
                result=found[key]
                if result['lookup_status'] in ('FOUND','SKU_EMPTY'):
                    new_sku.append(result)
                else:
                    fetch_errors.append({'item_id':key,'source':'SHOPIFY','status':result['lookup_status']})
        except Exception as exc:
            fetch_errors.append({'source':'SHOPIFY','items':batch,'error':str(exc)[:200]})
    if new_sku:
        sheet.call('POST',f'/values/{SKU_CACHE}!A1:append?valueInputOption=RAW&insertDataOption=INSERT_ROWS',
                   json={'values':[[r.get(f,'') for f in SKU_FIELDS] for r in new_sku]})
        sku_cache.update({r['item_id']:r for r in new_sku})
    need_mpn=[k for k in ordered if (k in sku_cache and not staff_code(sku_cache[k]['sku'])) and k not in mpn_cache][:mpn_limit]
    new_mpn=[]
    for item in need_mpn:
        try:new_mpn.append(fetch_mpn(merchant,account,item))
        except Exception as exc:fetch_errors.append({'item_id':item,'source':'GMC','error':str(exc)[:200]})
    if new_mpn:
        sheet.call('POST',f'/values/{CACHE}!A1:append?valueInputOption=RAW&insertDataOption=INSERT_ROWS',
                   json={'values':[[r.get(f,'') for f in CACHE_FIELDS] for r in new_mpn]})
        mpn_cache.update({r['item_id']:r for r in new_mpn})
    # Re-read both IDs and metadata for race protection before touching sheet values.
    for tab,(a,b,n) in TABS.items():
        if read_queue(sheet,tab,a,b,n)!=before[tab]:
            raise RuntimeError('CONCURRENT_PENDING_CHANGE '+tab)
    blocks=[]
    for tab,(first,second,n) in TABS.items():
        values=[['MPN','Staff Code','SKU']]
        for item in before[tab]:
            mpn=mpn_cache.get(item,{}).get('mpn','')
            sku=sku_cache.get(item,{}).get('sku','')
            values.append([mpn,staff_code(sku) or staff_code(mpn),sku])
        third=chr(ord(second)+1)
        blocks.append({'range':f"'{tab}'!{first}1:{third}{len(values)}",'values':values})
    sheet.call('POST','/values:batchUpdate',json={'valueInputOption':'RAW','data':blocks})
    # Update basic-filter width; leave any user-created filter views unmodified.
    meta=sheet.call('GET','?fields=sheets(properties(sheetId,title,gridProperties(rowCount)),basicFilter,filterViews)')
    requests=[]
    for entry in meta.get('sheets',[]):
        p=entry['properties'];t=p['title']
        if t not in TABS or entry.get('filterViews'):continue
        desired=TABS[t][2]+3
        filt=entry.get('basicFilter')
        if filt and filt.get('range',{}).get('endColumnIndex',0)>=desired:continue
        if filt:
            # Preserve current criteria and sort specs when expanding range.
            new_filter=dict(filt)
            new_filter['range']=dict(filt.get('range') or {})
            new_filter['range']['endColumnIndex']=desired
        else:
            new_filter={'range':{'sheetId':p['sheetId'],'startRowIndex':0,
                'endRowIndex':int(p.get('gridProperties',{}).get('rowCount',1000)),
                'startColumnIndex':0,'endColumnIndex':desired}}
        requests.append({'setBasicFilter':{'filter':new_filter}})
    if requests:sheet.call('POST',':batchUpdate',json={'requests':requests})
    details={k:staff_code(sku_cache.get(k,{}).get('sku')) or staff_code(mpn_cache.get(k,{}).get('mpn')) for k in ordered}
    tab_counts={}
    for tab,keys in before.items():
        tab_counts[tab]={
            'rows':len(keys),
            'sku_lookup_done':sum(k in sku_cache for k in keys),
            'sku_staff_resolved':sum(bool(staff_code(sku_cache.get(k,{}).get('sku'))) for k in keys),
            'mpn_lookup_done':sum(k in mpn_cache for k in keys),
            'mpn_staff_resolved':sum(bool(not staff_code(sku_cache.get(k,{}).get('sku')) and staff_code(mpn_cache.get(k,{}).get('mpn'))) for k in keys),
            'staff_unresolved':sum(not details[k] for k in keys),
            'sku_lookup_pending':sum(k not in sku_cache for k in keys),
            'mpn_fallback_pending':sum(k in sku_cache and not staff_code(sku_cache[k].get('sku')) and k not in mpn_cache for k in keys),
            'mpn_missing_or_invalid':sum(k in mpn_cache and not staff_code(mpn_cache[k].get('mpn')) and not staff_code(sku_cache.get(k,{}).get('sku')) for k in keys)
        }
    return {'account':account,'mode':'SKU_FIRST_MPN_FALLBACK','unique_pending':len(ordered),
            'new_shopify_lookups':len(new_sku),'new_mpn_lookups':len(new_mpn),
            'shopify_cached':len(sku_cache),'mpn_cached':len(mpn_cache),
            'staff_resolved':sum(bool(v) for v in details.values()),
            'staff_unresolved':sum(not v for v in details.values()),
            'staff_codes':sorted({v for v in details.values() if v}),
            'errors':fetch_errors,'gmc_write':False,'shopify_write':False,
            'tabs':{k:len(v) for k,v in before.items()},'tab_details':tab_counts,'incomplete':any(v['staff_unresolved'] for v in tab_counts.values())}

def main():
    p=argparse.ArgumentParser()
    p.add_argument('--out',default='out');p.add_argument('--limit',type=int,default=300)
    p.add_argument('--mpn-limit',type=int,default=100)
    p.add_argument('--rounds',type=int,default=1,help='Number of bounded lookup passes, maximum 5')
    a=p.parse_args()
    credentials=os.environ['GOOGLE_APPLICATION_CREDENTIALS']
    if not Path(credentials).exists():raise FileNotFoundError('Missing service account credentials')
    sheet=QuotaSafeSheets(GoogleSheets(os.environ['MATERIAL_SHEET_ID']))
    if not 1 <= a.rounds <= 5:raise ValueError('Rounds must be 1..5')
    client=MerchantClient.authorized()
    passes=[]
    for round_index in range(a.rounds):
        if round_index:
            # Per-user Sheets read quota resets approximately every minute.
            time.sleep(65)
        result=run(sheet,client,os.environ.get('GMC_ACCOUNT_ID',ACCOUNT),a.limit,a.mpn_limit)
        passes.append({'new_shopify_lookups':result['new_shopify_lookups'],
                       'new_mpn_lookups':result['new_mpn_lookups'],
                       'staff_resolved':result['staff_resolved']})
        if not result['new_shopify_lookups'] and not result['new_mpn_lookups']:break
    result['passes']=passes
    result['lookup_totals']={k:sum(x[k] for x in passes) for k in ('new_shopify_lookups','new_mpn_lookups')}
    Path(a.out).mkdir(parents=True,exist_ok=True)
    (Path(a.out)/'staff_sku_sync_summary.json').write_text(json.dumps(result,indent=2),encoding='utf-8')
    print(json.dumps(result,indent=2))

if __name__=='__main__':main()

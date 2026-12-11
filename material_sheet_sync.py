"""Google Sheets employee material review queue. Safe, idempotent, no GMC writes.

Tabs Pending_Material, Approved_Rules, History. Approved rules are stored persistently
in the online spreadsheet, never solely in ephemeral GitHub Actions cache.
"""
from __future__ import annotations
import argparse,csv,json,os,re,hashlib,datetime
from pathlib import Path
import requests
from material_rules import normalized as style_norm
from material_style_choices import style_candidates
from staff_learning import valid_staff_value,material_style_hints

PENDING_FIELDS=['item_id','shopify_product_id','shopify_variant_id','product_title','variant_style','resolved_style','material_decision','review_reason','scope','confirmed_style','confirmed_material','staff_note','status']
RULE_FIELDS=['rule_key','scope','item_id','style_key','confirmed_style','confirmed_material','source','approved_at']
HISTORY_FIELDS=PENDING_FIELDS+['rule_key','processed_at']
REVIEW_DECISIONS={'REVIEW_MISSING_STYLE','REVIEW_UNMAPPED_SUBTYPE','GENERIC_STYLE_REVIEW','COMPOSITE_REVIEW','CONFLICTING_PRODUCT_FAMILY','COLOR_DEPENDENT_REVIEW'}
DANGEROUS_STYLES={'shirt','shirts','jersey','jerseys','women','female','kid','kids','unisex','clothing','other',''}


def norm(text):
    return re.sub(r'[^a-z0-9]+',' ',str(text or '').lower()).strip()

def load_csv(path):
    with open(path,encoding='utf-8-sig',newline='') as f:return list(csv.DictReader(f))

def export_csv(path,rows,fields):
    p=Path(path);p.parent.mkdir(parents=True,exist_ok=True)
    with p.open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.DictWriter(f,fieldnames=fields,extrasaction='ignore');w.writeheader();w.writerows(rows)

def source_rows(audit):
    for r in load_csv(audit):
        if r.get('approved_material') or r.get('current_material') or r.get('shopify_status')!='SHOPIFY_VERIFIED':continue
        if r.get('material_decision') not in REVIEW_DECISIONS:continue
        yield r

def build_pending(audit,old_pending=(),rules=()):
    existing={r.get('item_id'):r for r in old_pending if r.get('item_id')}
    known={r['rule_key'] for r in rules}
    result=[]
    audit_rows=load_csv(audit)
    siblings={}
    for sibling in audit_rows:
        siblings.setdefault(str(sibling.get('shopify_product_id','')),[]).append(sibling)
    assigned_products=set()
    # Do not silently fold an employee-edited ITEM task into a PRODUCT approval.
    protected_products=set()
    for old in old_pending:
        edited=bool(old.get('confirmed_style') or old.get('confirmed_material') or old.get('staff_note') or old.get('status','PENDING') not in ('','PENDING'))
        if edited and old.get('scope','ITEM').strip().upper()=='ITEM':
            protected_products.add(str(old.get('shopify_product_id','')))
    for r in source_rows(audit):
        item=r['id'];old=existing.get(item,{})
        style=r.get('style_resolved') or r.get('variant_style') or ''
        pid=str(r.get('shopify_product_id',''))
        sib=siblings.get(pid,[])
        styles={style_norm(x.get('style_resolved') or x.get('variant_style') or '') for x in sib}
        known_materials={norm(x.get('approved_material') or x.get('current_material')) for x in sib if x.get('approved_material') or x.get('current_material')}
        safe_product=bool(pid not in protected_products and pid and pid.isdigit() and len(styles)==1 and len(known_materials)<=1 and all(x.get('shopify_status')=='SHOPIFY_VERIFIED' for x in sib))
        # Migrate untouched legacy ITEM tasks to PRODUCT; preserve edited rows verbatim.
        edited=bool(old.get('confirmed_style') or old.get('confirmed_material') or old.get('staff_note') or (old.get('status','PENDING') not in ('','PENDING')))
        chosen_scope=(old.get('scope') if edited or old.get('scope')=='STYLE' else None) or ('PRODUCT' if safe_product else 'ITEM')
        if chosen_scope=='PRODUCT' and not safe_product:chosen_scope='ITEM'
        if chosen_scope=='PRODUCT' and pid in assigned_products:continue
        entry={'item_id':item,'shopify_product_id':r.get('shopify_product_id',''),
               'shopify_variant_id':r.get('shopify_variant_id',''),'product_title':r.get('title',''),
               'variant_style':r.get('variant_style',''),'resolved_style':style,
               'material_decision':r.get('material_decision',''),'review_reason':r.get('material_reason',''),
               'scope':chosen_scope,
               'confirmed_style':old.get('confirmed_style',''), 'confirmed_material':old.get('confirmed_material',''),
               'staff_note':old.get('staff_note',''),'status':old.get('status') or 'PENDING'}
        if rule_key(entry) in known:continue
        if chosen_scope=='PRODUCT':
            assigned_products.add(pid)
            entry['review_reason']=str(entry['review_reason'])+'; PRODUCT_SCOPE: confirm all variants under Product ID share the approved fabric'
        result.append(entry)
    return result

def rule_key(p):
    if p.get('scope','ITEM').strip().upper()=='PRODUCT':
        return 'PRODUCT:'+str(p.get('shopify_product_id',''))
    if p.get('scope','ITEM').strip().upper()=='STYLE':
        return 'STYLE:'+style_norm(p.get('confirmed_style') or p.get('resolved_style'))
    return 'ITEM:'+p['item_id']

def normalize_material(text):
    """Preserve staff-approved composition verbatim; check transport safety only.

    Do not infer global fabric rules from this value.
    """
    s=' '.join(str(text or '').strip().split())
    if not valid_staff_value(s) or s.casefold() in ('yes','no','other','none'):return ''
    percentages=[int(x) for x in re.findall(r'(?<!\d)(\d{1,3})\s*%',s)]
    if percentages and (sum(percentages)!=100 or any(x>100 for x in percentages)):return ''
    return s

def validate_pending(p):
    item=p.get('item_id','').strip()
    if not re.fullmatch(r'shopify_[A-Za-z]{2}_\d+_\d+',item):return 'INVALID_ITEM_ID'
    if p.get('status','').strip().upper() not in ('APPROVE','CONFIRMED','INVALID_MATERIAL'):return 'WAITING_FOR_STAFF'
    material=normalize_material(p.get('confirmed_material'))
    if not material:return 'INVALID_MATERIAL'
    style=(p.get('confirmed_style') or p.get('resolved_style') or '').strip()
    if not style:return 'STYLE_REQUIRED'
    scope=p.get('scope','ITEM').strip().upper()
    if scope not in ('ITEM','PRODUCT','STYLE'):return 'INVALID_SCOPE'
    if scope=='PRODUCT':
        match=re.fullmatch(r'shopify_[A-Za-z]{2}_(\d+)_(\d+)',item)
        if not match or match.group(1)!=str(p.get('shopify_product_id','')):
            return 'PRODUCT_ID_MISMATCH'
    if scope=='STYLE':
        if norm(style) in DANGEROUS_STYLES:return 'GENERIC_STYLE_NOT_GLOBAL'
        if style_norm(style)!=style_norm(p.get('resolved_style')):return 'STYLE_SCOPE_MUST_MATCH_VERIFIED_STYLE'
    return 'VALID'

def ingest(pending,existing_rules,history):
    """Pure transaction: rule persistence before removing pending; reject conflicts."""
    seen={r['rule_key']:r for r in existing_rules if r.get('rule_key')}
    remaining=[];new_rules=[];new_history=[];stats={}
    stamp=datetime.datetime.now(datetime.timezone.utc).isoformat()
    for p in pending:
        p=dict(p);v=validate_pending(p); key=rule_key(p)
        if v!='VALID':
            if v!='WAITING_FOR_STAFF':p['status']=v
            remaining.append(p);stats[v]=stats.get(v,0)+1;continue
        new={'rule_key':key,'scope':p.get('scope','ITEM').strip().upper(),
             'item_id':p['item_id'] if p.get('scope','ITEM').strip().upper() in ('ITEM','PRODUCT') else '',
             'style_key':style_norm(p.get('confirmed_style') or p.get('resolved_style')),
             'confirmed_style':p.get('confirmed_style') or p.get('resolved_style'),
             'confirmed_material':normalize_material(p['confirmed_material']),
             'source':'GOOGLE_SHEETS_STAFF','approved_at':stamp}
        old=seen.get(key)
        if old and (norm(old['confirmed_material'])!=norm(new['confirmed_material']) or norm(old['confirmed_style'])!=norm(new['confirmed_style'])):
            p['status']='RULE_CONFLICT';remaining.append(p);stats['RULE_CONFLICT']=stats.get('RULE_CONFLICT',0)+1;continue
        if not old:
            seen[key]=new;new_rules.append(new)
        if not any(h.get('rule_key')==key and h.get('item_id')==p['item_id'] for h in history+new_history):
            new_history.append({**p,'rule_key':key,'processed_at':stamp})
        stats['APPROVED']=stats.get('APPROVED',0)+1
    return remaining,existing_rules+new_rules,history+new_history,stats

def validate_employee_sheet_header(tab, observed, expected):
    """Accept harmless formatting and allowed trailing helper columns, not reordered inputs.

    The canonical employee columns remain at their original positions; Google Sheets
    strips trailing blank cells from a values.get response.  No implicit insertion,
    shifting, deleting, or modifying user columns is permitted.
    """
    import unicodedata
    def clean(v):
        v=unicodedata.normalize('NFKC', str(v or '')).replace('\ufeff','').replace('\u200b','')
        return ' '.join(v.strip().split()).casefold()
    actual=[clean(v) for v in observed]
    required=[clean(v) for v in expected]
    if actual[:len(required)]!=required:
        for i, want in enumerate(required):
            got=actual[i] if i<len(actual) else '<missing>'
            if got!=want:
                raise ValueError(f'{tab} headers wrong at column {i+1}: expected {expected[i]!r}, got {observed[i] if i<len(observed) else "<missing>"!r}; do not overwrite user sheet')
    # The worker owns only the fixed legacy prefix; remaining helper columns
    # belong to the SKU/MPN employee enrichment and are left untouched.
    return True

class GoogleSheets:
    """Sheets API v4, using existing GCP service-account secret with Sheets scope."""
    def __init__(self,spreadsheet_id):
        from google.oauth2 import service_account
        from google.auth.transport.requests import Request
        path=os.environ['GOOGLE_APPLICATION_CREDENTIALS']
        cred=service_account.Credentials.from_service_account_file(path,scopes=['https://www.googleapis.com/auth/spreadsheets'])
        cred.refresh(Request())
        self.token=cred.token;self.id=spreadsheet_id
    def call(self,method,url,**kw):
        r=requests.request(method,'https://sheets.googleapis.com/v4/spreadsheets/'+self.id+url,
                           headers={'Authorization':'Bearer '+self.token},timeout=90,**kw)
        if not r.ok:raise RuntimeError('Sheets API '+str(r.status_code)+': '+r.text[:350])
        return r.json() if r.content else {}
    def get_tab(self,tab,fields):
        data=self.call('GET','/values/'+tab+'!A1:Z100000').get('values',[])
        if not data:return []
        validate_employee_sheet_header(tab,data[0],fields)
        return [dict(zip(fields,row+['']*(len(fields)-len(row)))) for row in data[1:] if any(str(v).strip() for v in row)]
    def set_tab(self,tab,rows,fields):
        data=[fields]+[[str(r.get(k,'')) for k in fields] for r in rows]
        # Replace values only, never delete a worksheet or its formatting.
        self.call('POST','/values/'+tab+'!A1:Z100000:clear',json={})
        self.call('PUT','/values/'+tab+'!A1?valueInputOption=RAW',json={'values':data})
    def ensure_material_scope_dropdown(self):
        """Keep live Sheets data-validation aligned with ITEM/PRODUCT/STYLE rules.

        This updates ONLY Pending_Material column I (scope), not values, employee
        edits, other columns, or the table's existing header/formatting.
        """
        metadata=self.call('GET','?fields=sheets(properties(sheetId,title,gridProperties(rowCount)))')
        matched=[x['properties'] for x in metadata.get('sheets',[])
                 if x.get('properties',{}).get('title')=='Pending_Material']
        if len(matched)!=1:raise ValueError('Pending_Material tab missing or duplicated')
        prop=matched[0]
        n=int(prop.get('gridProperties',{}).get('rowCount',0))
        if n<2:raise ValueError('Pending_Material has no data rows; check sheet grid')
        self.call('POST',':batchUpdate',json={'requests':[{'setDataValidation':{
            'range':{'sheetId':prop['sheetId'],'startRowIndex':1,'endRowIndex':n,
                     'startColumnIndex':8,'endColumnIndex':9},
            'rule':{'condition':{'type':'ONE_OF_LIST','values':[
                {'userEnteredValue':'ITEM'}, {'userEnteredValue':'PRODUCT'},
                {'userEnteredValue':'STYLE'}]},
                    'strict':True,'showCustomUi':True}}}]})

    def ensure_material_style_dropdowns(self,pending,learned_styles=None):
        """Refresh per-row J suggestions without altering employee-entered values.

        Called AFTER Pending_Material is reconciled so Google Sheets row indices match.
        Uses dropdown candidates only as hints, not an approval decision.
        The allow-custom setting is important for genuinely unknown styles.
        """
        metadata=self.call('GET','?fields=sheets(properties(sheetId,title,gridProperties(rowCount)))')
        match=[x['properties'] for x in metadata.get('sheets',[])
               if x.get('properties',{}).get('title')=='Pending_Material']
        if len(match)!=1:raise ValueError('Pending_Material missing or duplicated')
        props=match[0];sid=props['sheetId'];grid=int(props.get('gridProperties',{}).get('rowCount',0))
        if grid<len(pending)+1:raise ValueError('Pending_Material row count smaller than queue')
        # Refresh only the validation rule in column J, never style cell values.
        # Blank out stale suggestions for removed/changed rows within the grid.
        req=[{'setDataValidation':{'range':{'sheetId':sid,'startRowIndex':1,
             'endRowIndex':grid,'startColumnIndex':9,'endColumnIndex':10}}}]
        for idx,row in enumerate(pending,1):
            candidates=style_candidates(row,learned_styles=learned_styles)
            if not candidates:continue  # Unknown subtype: manual verification required.
            req.append({'setDataValidation':{
                'range':{'sheetId':sid,'startRowIndex':idx,'endRowIndex':idx+1,
                         'startColumnIndex':9,'endColumnIndex':10},
                'rule':{'condition':{'type':'ONE_OF_LIST','values':[
                    {'userEnteredValue':c} for c in candidates]},
                    'strict':False,'showCustomUi':True}}})
        # Avoid Google Sheets request-count or payload limits.
        for start in range(0,len(req),100):
            self.call('POST',':batchUpdate',json={'requests':req[start:start+100]})

    def verify_tabs(self):
        d=self.call('GET','?fields=sheets.properties.title')
        titles={x['properties']['title'] for x in d.get('sheets',[])}
        needed={'Pending_Material','Approved_Rules','History'}
        if not needed.issubset(titles):raise ValueError('Missing spreadsheet tabs: '+str(sorted(needed-titles)))

def append_rows(sheet,tab,rows,fields):
    if rows:
        sheet.call('POST','/values/'+tab+'!A1:append?valueInputOption=RAW&insertDataOption=INSERT_ROWS',
                   json={'values':[[str(r.get(k,'')) for k in fields] for r in rows]})

def reconcile_material_pending(sheet,snapshot,desired):
    """Preserve staff edits. Delete handled rows only after verifying a fresh snapshot."""
    tab='Pending_Material'
    latest=sheet.get_tab(tab,PENDING_FIELDS)
    if latest!=snapshot:raise RuntimeError('CONCURRENT_SHEET_CHANGE: Pending_Material; retry')
    keys=[r['item_id'] for r in snapshot]
    if len(keys)!=len(set(keys)):raise ValueError('DUPLICATE_PENDING_MATERIAL')
    target={r['item_id'] for r in desired}
    removals=[i+1 for i,r in enumerate(snapshot) if r['item_id'] not in target]
    additions=[r for r in desired if r['item_id'] not in set(keys)]
    append_rows(sheet,tab,additions,PENDING_FIELDS)
    if removals:
        actual=sheet.get_tab(tab,PENDING_FIELDS)
        if actual[:len(snapshot)]!=snapshot:
            raise RuntimeError('CONCURRENT_SHEET_CHANGE_AFTER_APPEND: Pending_Material; refusing to delete')
        sheets=sheet.call('GET','?fields=sheets.properties(sheetId,title)')['sheets']
        sid=next(x['properties']['sheetId'] for x in sheets if x['properties']['title']==tab)
        sheet.call('POST',':batchUpdate',json={'requests':[
            {'deleteDimension':{'range':{'sheetId':sid,'dimension':'ROWS','startIndex':i,'endIndex':i+1}}}
            for i in sorted(removals,reverse=True)]})

def sync(out,spreadsheet_id=None,local_only=False):
    out=Path(out); audit=out/'audit.csv'; assert audit.exists(),audit
    if local_only:
        pending=load_csv(out/'Pending_Material.csv') if (out/'Pending_Material.csv').exists() else []
        approved=load_csv(out/'Approved_Rules.csv') if (out/'Approved_Rules.csv').exists() else []
        history=load_csv(out/'History.csv') if (out/'History.csv').exists() else []
    else:
        sheet=GoogleSheets(spreadsheet_id or os.environ['MATERIAL_SHEET_ID'])
        sheet.verify_tabs()
        sheet.ensure_material_scope_dropdown()
        pending=sheet.get_tab('Pending_Material',PENDING_FIELDS)
        approved=sheet.get_tab('Approved_Rules',RULE_FIELDS)
        history=sheet.get_tab('History',HISTORY_FIELDS)
    # Do not accept edited offer/product identities from staff. ID fields are immutable.
    by_id={r['id']:r for r in load_csv(audit)}
    for p in pending:
        source=by_id.get(p.get('item_id'))
        if not source or (source.get('shopify_product_id')!=p.get('shopify_product_id') or
                          source.get('shopify_variant_id')!=p.get('shopify_variant_id')):
            raise ValueError('Pending row has unknown or modified Shopify IDs: '+str(p.get('item_id')))
    # Historical approvals rely on original Shopify evidence. Fail closed if a cache
    # snapshot lacks those files, rather than silently dropping approved materials.
    existing=by_id.values()
    needs_hoodie=any(r.get('style_resolution_source')=='SHOPIFY_DESCRIPTION' and r.get('approved_material') for r in existing)
    needs_shirt=any(r.get('style_resolution_source')=='SHOPIFY_EXACT_VARIANT_REFETCH' and r.get('approved_material') for r in existing)
    if needs_hoodie and not (out/'style_description_evidence.csv').exists():
        raise ValueError('Missing Hoodie Shopify evidence; refusing destructive audit rebuild')
    if needs_shirt and not (out/'shirt_jersey_style_evidence.csv').exists():
        raise ValueError('Missing Shirt/Jersey Shopify evidence; refusing destructive audit rebuild')
    # Fail closed when a PRODUCT-scoped approval conflicts with sibling data.
    for r in pending:
        if r.get('status','').strip().upper() in ('APPROVE','CONFIRMED','INVALID_MATERIAL') and r.get('scope','').strip().upper()=='PRODUCT':
            pid=r.get('shopify_product_id','')
            siblings=[x for x in by_id.values() if str(x.get('shopify_product_id',''))==pid]
            styles={style_norm(x.get('style_resolved') or x.get('variant_style') or '') for x in siblings}
            known={norm(x.get('approved_material') or x.get('current_material')) for x in siblings if x.get('approved_material') or x.get('current_material')}
            if len(styles)!=1 or (len(known)>0 and known!={norm(r.get('confirmed_material'))}):
                raise ValueError('PRODUCT_MATERIAL_SCOPE_CONFLICT: '+pid)
            if any(x.get('shopify_status')!='SHOPIFY_VERIFIED' for x in siblings):
                raise ValueError('PRODUCT_MATERIAL_SHOPIFY_UNVERIFIED: '+pid)
    # Existing ITEM overrides must never silently disagree with a new product-wide rule.
    for r in pending:
        if r.get('status','').strip().upper() in ('APPROVE','CONFIRMED','INVALID_MATERIAL') and r.get('scope','').strip().upper()=='PRODUCT':
            pid=r.get('shopify_product_id','')
            for key_rule in approved:
                if key_rule.get('scope')!='ITEM':continue
                item=key_rule.get('item_id','')
                m=re.fullmatch(r'shopify_[A-Za-z]{2}_(\d+)_\d+',item)
                if m and m.group(1)==pid and norm(key_rule.get('confirmed_material'))!=norm(r.get('confirmed_material')):
                    raise ValueError('EXISTING_ITEM_MATERIAL_CONFLICT: '+pid)
    remaining,rules,hist,stats=ingest(pending,approved,history)
    # Persist history + rules BEFORE clearing Pending; restart is idempotent.
    if local_only:
        export_csv(out/'Approved_Rules.csv',rules,RULE_FIELDS)
        export_csv(out/'History.csv',hist,HISTORY_FIELDS)
    else:
        if sheet.get_tab('Approved_Rules',RULE_FIELDS)!=approved or sheet.get_tab('History',HISTORY_FIELDS)!=history:
            raise RuntimeError('CONCURRENT_RULE_CHANGE: Material sync; retry safely')
        append_rows(sheet,'Approved_Rules',rules[len(approved):],RULE_FIELDS)
        append_rows(sheet,'History',hist[len(history):],HISTORY_FIELDS)
    # Export rules snapshot for unified audit; rules survive GitHub cache expiry in Sheets.
    export_csv(out/'sheet_approved_rules.csv',rules,RULE_FIELDS)
    # Rebuild existing audit using the persistent staff rules before generating pending.
    from unified_rules import rebuild
    rebuild(out)
    new_pending=build_pending(audit,remaining,rules)
    if local_only:export_csv(out/'Pending_Material.csv',new_pending,PENDING_FIELDS)
    else:
        reconcile_material_pending(sheet,pending,new_pending)
        # Re-read live queue: existing rows can have moved after reconciliation.
        live=sheet.get_tab('Pending_Material',PENDING_FIELDS)
        learned_styles,_=material_style_hints(list(by_id.values()),rules)
        sheet.ensure_material_style_dropdowns(live,learned_styles=learned_styles)
    report={'pending_before':len(pending),'approved_rules':len(rules),'new_rules':len(rules)-len(approved),
            'pending_after':len(new_pending),'status':stats,'gmc_write':False}
    (out/'material_sheet_sync_summary.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
    return report

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--out',default='out');p.add_argument('--sheet-id');p.add_argument('--local',action='store_true')
    args=p.parse_args();print(json.dumps(sync(args.out,args.sheet_id,args.local),indent=2))

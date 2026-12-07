"""Read-only GMC Color/Pattern human-in-the-loop Google Sheets sync.

Existing Material tabs untouched. Rows are validated and persisted in Approved_Attributes
before being removed from Pending_*; no GMC / Shopify writes. Evidence is cached
for reprocessing. Staff rules are ITEM scoped for Color and PRODUCT scoped for Pattern.
"""
from __future__ import annotations
import argparse,csv,datetime,html,json,os,re
from pathlib import Path
from material_sheet_sync import GoogleSheets,load_csv,export_csv
from staff_learning import valid_staff_value,report as learning_report,hint as learning_hint
from engine import color_mentions,description_pattern_candidates,PATTERNS,plain,is_missing_color
from color_title_rules import apply_title_color
from pattern_title_description_rules import apply_pattern_fallback

PENDING_FIELDS=['item_id','product_id','variant_id','product_title','variant_options','attribute','current_value','suggested_value','evidence','evidence_source','scope','confirmed_value','staff_note','status','validation_message']
RULE_FIELDS=['rule_key','attribute','scope','item_id','product_id','confirmed_value','source','approved_at']
HISTORY_FIELDS=PENDING_FIELDS+['rule_key','processed_at']
ATTRIBUTES=('COLOR','PATTERN')
TAB_PENDING={'COLOR':'Pending_Color','PATTERN':'Pending_Pattern'}
TAB_RULES='Approved_Attributes'
TAB_HISTORY='Attribute_History'
TAB_NAMES=[*TAB_PENDING.values(),TAB_RULES,TAB_HISTORY]
SAFE_COLOR=re.compile(r'^[A-Za-z][A-Za-z0-9 /&()+,.-]{1,75}$')
SAFE_PATTERN=re.compile(r'^[A-Za-z][A-Za-z0-9 /&()+,.-]{1,75}$')
AMBIGUOUS={'one color','one colour','unknown','n a','na','none','not sure','tbd','other','default title','yes','no'}

def norm(s):return re.sub(r'[^a-z0-9]+',' ',str(s or '').casefold()).strip()

def is_missing(row,attribute):
    a=attribute.lower()
    if attribute=='COLOR':return is_missing_color(row.get('current_color')) and not row.get('approved_color')
    return not str(row.get('current_pattern','')).strip() and not row.get('approved_pattern') and row.get('pattern_qa')!='STAFF_NOT_APPLICABLE'

def explicit_color_description(description):
    """Only labels explicitly describing product color, never arbitrary design color."""
    d=plain(description)
    segments=re.findall(r'(?i)\b(?:shirt color|garment color|base color|fabric color|color of (?:the )?(?:shirt|garment))\s*[:=-]\s*([^.;\n]{1,75})',d)
    found=[]
    for seg in segments:
        names=color_mentions(seg)
        if len(names)==1:found.append(names[0])
    unique=list(dict.fromkeys(found))
    return unique[0] if len(unique)==1 else ''

def candidate(row,attribute,evidence=None):
    """Propose; do NOT auto-approve ambiguous evidence."""
    key=attribute.lower()
    source=evidence or {}
    if row.get('proposed_'+key):
        return row.get('proposed_'+key,''),row.get(key+'_evidence',''),'AUDIT_'+row.get(key+'_qa','')
    title=source.get('shopify_title','') or row.get('title','')
    desc=source.get('description','')
    option=source.get('selected_color','')
    if attribute=='COLOR':
        if option and norm(option) not in AMBIGUOUS:
            return option,'Shopify verified Color variant: '+option,'SHOPIFY_VARIANT'
        # Title describing *garment color* can be suggested but requires staff review.
        match=re.search(r'(?i)\b(?:shirt|jersey|hoodie|polo|tee|t-shirt)\s+(?:in\s+)?(black|white|blue|red|green|pink|yellow|purple|navy|gray|grey)\b',title)
        if match:return match.group(1).title(),'Shopify title: '+title[:240],'SHOPIFY_TITLE_REVIEW'
        desc_color=explicit_color_description(desc)
        if desc_color:return desc_color,'Shopify description explicit garment color','SHOPIFY_DESCRIPTION_REVIEW'
    else:
        found=[name for name,rx in PATTERNS.items() if re.search(rx,title,re.I)]
        if len(found)==1:return found[0],'Shopify title: '+title[:240],'SHOPIFY_TITLE_REVIEW'
        suggested,ev,_=description_pattern_candidates(desc)
        if suggested:return suggested,ev,'SHOPIFY_DESCRIPTION_REVIEW'
    return '',('Checked Shopify product and description' if source else 'Audit only; Shopify description refetch required'),('SHOPIFY_CHECKED_NO_MATCH' if source else 'REFETCH_REQUIRED')

def explicit_pattern_description(description):
    """Only product-specific explicitly labeled pattern, not incidental motifs.

    Single-line pattern fields are authoritative; broad marketing text is not.
    """
    d=plain(description)
    matches=[]
    for m in re.finditer(r'(?i)(?:^|[.;])\s*(?:fabric\s+)?(?:design\s+)?pattern\s*[:=-]\s*([^.;]{1,90})',d):
        names=[name for name,rx in PATTERNS.items() if re.search(rx,m.group(1),re.I)]
        if len(names)==1:matches.append(names[0])
    unique=list(dict.fromkeys(matches))
    return unique[0] if len(unique)==1 else ''

def explicit_pattern_title(title):
    """Only a unique pattern explicitly named as pattern/print in Shopify title."""
    t=plain(title)
    matches=[]
    for name,rx in PATTERNS.items():
        if re.search(r'(?i)(?:'+rx+r')\s+(?:pattern|print)\b',t) or re.search(r'(?i)\b(?:pattern|print)\s*(?::|-)?\s*(?:'+rx+r')',t):
            matches.append(name)
    return matches[0] if len(matches)==1 else ''

def strict_auto_candidates(rows,evidence,trace=None):
    """Auto approve only explicit garment color or explicitly labeled pattern.
    Check source IDs and avoid overwriting existing values.
    """
    result={'COLOR':0,'PATTERN':0}
    if trace is None:trace={}
    for r in rows:
        e=evidence.get(r['id'],{})
        if r.get('shopify_status')!='SHOPIFY_VERIFIED' or e.get('evidence_status')!='VERIFIED':continue
        if str(e.get('product_id'))!=str(r.get('shopify_product_id')) or str(e.get('variant_id'))!=str(r.get('shopify_variant_id')):continue
        desc=e.get('description','')
        if is_missing(r,'COLOR'):
            value=explicit_color_description(desc)
            if value and SAFE_COLOR.fullmatch(value) and norm(value) not in AMBIGUOUS:
                r['approved_color']=value;r['proposed_color']=value
                r['color_qa']='COLOR_EXPLICIT_DESCRIPTION_VERIFIED'
                r['color_evidence']='SHOPIFY_DESCRIPTION_EXPLICIT_GARMENT_COLOR'
                trace[(r['id'],'COLOR')]={'evidence_source':'DESCRIPTION','evidence_text':explicit_color_field_evidence(desc), 'rule_id':'COLOR_GARMENT_LABEL_V1351'}
                clear_stale_reason(r,'COLOR');result['COLOR']+=1
        if is_missing(r,'PATTERN'):
            from_desc=explicit_pattern_description(desc)
            from_title=explicit_pattern_title(e.get('shopify_title',''))
            value=from_title or from_desc
            if from_title and from_desc and from_title!=from_desc:value=''
            if value and SAFE_PATTERN.fullmatch(value):
                r['approved_pattern']=value;r['proposed_pattern']=value
                r['pattern_qa']='PATTERN_EXPLICIT_TITLE_VERIFIED' if from_title else 'PATTERN_EXPLICIT_DESCRIPTION_VERIFIED'
                r['pattern_evidence']='SHOPIFY_TITLE_EXPLICIT_PATTERN' if from_title else 'SHOPIFY_DESCRIPTION_EXPLICIT_PATTERN_FIELD'
                trace[(r['id'],'PATTERN')]={'evidence_source':'TITLE' if from_title else 'DESCRIPTION',
                    'evidence_text':e.get('shopify_title','')[:500] if from_title else explicit_pattern_field_evidence(desc),
                    'rule_id':'PATTERN_EXPLICIT_TITLE_V1351' if from_title else 'PATTERN_LABELED_DESCRIPTION_V1351'}
                clear_stale_reason(r,'PATTERN');result['PATTERN']+=1
    return result

def explicit_color_field_evidence(description):
    text=plain(description)
    m=re.search(r'(?i)\b(?:shirt color|garment color|base color|fabric color|color of (?:the )?(?:shirt|garment))\s*[:=-]\s*([^.;\n]{1,75})',text)
    return m.group(0)[:300] if m else ''

def explicit_pattern_field_evidence(description):
    text=plain(description)
    m=re.search(r'(?i)(?:^|[.;])\s*(?:fabric\s+)?(?:design\s+)?pattern\s*[:=-]\s*([^.;]{1,90})',text)
    return m.group(0).strip()[:300] if m else ''

def validate_auto_evidence(rows,changes):
    by_id={r['id']:r for r in rows}
    expected={
      'PATTERN_EXPLICIT_TITLE_VERIFIED':('TITLE','SHOPIFY_TITLE_EXPLICIT_PATTERN','PATTERN_EXPLICIT_TITLE_V1351'),
      'PATTERN_GMC_TITLE_VERIFIED':('GMC_TITLE','GMC_TITLE_PATTERN','PATTERN_TITLE_DESC_V1353'),
      'PATTERN_SHOPIFY_TITLE_VERIFIED':('SHOPIFY_TITLE','SHOPIFY_TITLE_PATTERN','PATTERN_TITLE_DESC_V1353'),
      'PATTERN_DESIGN_DESCRIPTION_VERIFIED':('SHOPIFY_DESCRIPTION','SHOPIFY_DESCRIPTION_PATTERN','PATTERN_TITLE_DESC_V1353'),
      'PATTERN_EXPLICIT_DESCRIPTION_VERIFIED':('DESCRIPTION','SHOPIFY_DESCRIPTION_EXPLICIT_PATTERN_FIELD','PATTERN_LABELED_DESCRIPTION_V1351'),
      'COLOR_EXPLICIT_DESCRIPTION_VERIFIED':('DESCRIPTION','SHOPIFY_DESCRIPTION_EXPLICIT_GARMENT_COLOR','COLOR_GARMENT_LABEL_V1351'),
      'COLOR_SHOPIFY_VARIANT_REFETCH_VERIFIED':('VARIANT','SHOPIFY_VERIFIED_VARIANT_COLOR','COLOR_EXACT_VARIANT_V1351'),
      'COLOR_TITLE_VERIFIED':('TITLE','SHOPIFY_OR_GMC_TITLE_COLOR',None),
    }
    for change in changes:
        status=change.get('qa_status','')
        if status not in expected:continue  # leave prior approved rules untouched
        source,prefix,rule=expected[status]
        if change.get('evidence_source')!=source or (rule is not None and change.get('rule_id')!=rule) or not change.get('evidence_text'):
            raise ValueError('AUTO_EVIDENCE_MISMATCH '+change['item_id']+' '+status)
        row=by_id[change['item_id']]
        attr=change['attribute'].lower()
        if row.get(attr+'_evidence','').split(':')[0]!=prefix:
            raise ValueError('AUTO_EVIDENCE_STATUS_MISMATCH '+change['item_id'])
        if row.get('approved_'+attr)!=change.get('new_value'):
            raise ValueError('AUTO_EVIDENCE_VALUE_MISMATCH '+change['item_id'])

def evidence_map(out):
    path=Path(out)/'attribute_shopify_evidence.csv'
    return {r['item_id']:r for r in load_csv(path)} if path.exists() else {}

def reconcile_legacy_pattern_source(rows,evidence):
    """Resolve only V1.3.5's known Title/Description label mismatch.

    Existing unrelated approvals are never re-evaluated. Missing original Shopify
    evidence is a review condition, never an assumed approval.
    """
    report=[]
    for r in rows:
        if (r.get('pattern_qa')!='PATTERN_EXPLICIT_DESCRIPTION_VERIFIED'
            or r.get('pattern_evidence')!='SHOPIFY_TITLE_EXPLICIT_PATTERN'
            or not r.get('approved_pattern')):continue
        e=evidence.get(r['id'],{})
        valid=(e.get('evidence_status')=='VERIFIED'
               and str(e.get('product_id'))==str(r.get('shopify_product_id'))
               and str(e.get('variant_id'))==str(r.get('shopify_variant_id')))
        explicit=explicit_pattern_title(e.get('shopify_title','')) if valid else ''
        matched=explicit and norm(explicit)==norm(r.get('approved_pattern'))
        if matched:
            r['pattern_qa']='PATTERN_EXPLICIT_TITLE_VERIFIED'
            decision='REPAIRED_LABEL_WITH_SHOPIFY_TITLE'
        else:
            r['proposed_pattern']=r.get('approved_pattern','')
            r['approved_pattern']=''
            r['pattern_qa']='PATTERN_SOURCE_RECHECK_REQUIRED'
            reason='pattern_source_recheck_required'
            reasons=[x.strip() for x in r.get('review_reason','').split(';') if x.strip()]
            if reason not in reasons:reasons.append(reason)
            r['review_reason']='; '.join(reasons)
            decision='QUARANTINED_UNVERIFIED_TITLE_SOURCE'
        report.append({'item_id':r['id'],'previous_qa':'PATTERN_EXPLICIT_DESCRIPTION_VERIFIED',
                       'decision':decision,'expected_pattern':r.get('proposed_pattern',''),
                       'shopify_title':e.get('shopify_title','') if valid else '',
                       'shopify_evidence_verified':bool(valid)})
    return report

def build_pending(rows,attribute,old=(),rules=(),evidence=None,learned=None):
    evidence=evidence or {}
    previous={r['item_id']:r for r in old if r.get('item_id')}
    saved={r['rule_key']:r for r in rules}
    group={}
    for r in rows:
        if r.get('shopify_status')!='SHOPIFY_VERIFIED' or not is_missing(r,attribute):continue
        # Do not ask employees to decide before Shopify Title/Description is re-fetched.
        if r['id'] not in evidence or evidence[r['id']].get('evidence_status')!='VERIFIED':
            # Preserve existing staff work if an evidence cache is missing.
            if r['id'] in previous:group[('COLOR:ITEM:'+r['id'] if attribute=='COLOR' else 'PATTERN:PRODUCT:'+r.get('shopify_product_id',''))]=previous[r['id']]
            continue
        item=r['id'];pid=r.get('shopify_product_id',''); vid=r.get('shopify_variant_id','')
        scope='ITEM' if attribute=='COLOR' else 'PRODUCT'
        key=('COLOR:ITEM:'+item if attribute=='COLOR' else 'PATTERN:PRODUCT:'+pid)
        if key in saved:continue
        # Pattern is product-level, one task per product, even if multiple variant IDs.
        if key in group:continue
        suggested,proof,src=candidate(r,attribute,evidence.get(item))
        learned_suggestion=learning_hint(r,attribute,learned or {})
        if learned_suggestion and not suggested:
            suggested=learned_suggestion['value']
            proof='Employee-approved matching title/variant from %d independent products; SUGGESTION ONLY'%learned_suggestion['independent_products']
            src='STAFF_LEARNED_SUGGESTION_ONLY'
        prior=previous.get(item,{})
        entry={'item_id':item,'product_id':pid,'variant_id':vid,'product_title':r.get('title',''),
               'variant_options':r.get('variant_options',''),'attribute':attribute,
               'current_value':r.get('current_'+attribute.lower(),''),'suggested_value':suggested,
               'evidence':proof,'evidence_source':src,'scope':scope,
               'confirmed_value':prior.get('confirmed_value',''),'staff_note':prior.get('staff_note',''),
               'status':prior.get('status') or 'PENDING','validation_message':prior.get('validation_message','')}
        group[key]=entry
    tasks=list(group.values())
    if attribute=='PATTERN':
        tasks=group_pattern_pending(tasks)
    return tasks

def group_pattern_pending(tasks):
    from pattern_group_queue import group_records
    bypid={r['product_id']:r for r in tasks}
    result=[]
    for grp in group_records(tasks):
        pids=grp['product_ids'].split('|')
        if len(pids)==1:
            result.append(bypid[pids[0]]);continue
        members=[bypid[pid] for pid in pids]
        # Never hide an already completed or edited staff decision behind an aggregate row.
        if any(x.get('status','PENDING').upper() not in ('','PENDING') or x.get('confirmed_value') or x.get('staff_note') for x in members):
            result.extend(members);continue
        base=dict(members[0])
        base['product_id']='|'.join(pids)
        base['scope']='PRODUCT_GROUP'
        base['variant_options']='Grouped product IDs: '+base['product_id']
        base['product_title']=grp['example_titles'][:24000]
        base['evidence_source']='PRODUCT_GROUP: '+grp['design_code']
        result.append(base)
    return result

def key_of(p):
    a=p.get('attribute','').upper(); s=p.get('scope','').upper()
    if a=='COLOR':return 'COLOR:ITEM:'+p.get('item_id','')
    if s=='PRODUCT_GROUP':return 'PATTERN:GROUP:'+p.get('product_id','')
    return 'PATTERN:PRODUCT:'+p.get('product_id','')

def validate(p,source):
    a=p.get('attribute','').upper(); s=p.get('scope','').upper()
    if a not in ATTRIBUTES or (s!=('ITEM' if a=='COLOR' else 'PRODUCT') and not (a=='PATTERN' and s=='PRODUCT_GROUP')):return 'INVALID_SCOPE_OR_ATTRIBUTE'
    if s=='PRODUCT_GROUP':
        ids=p.get('product_id','').split('|')
        if len(ids)<2 or len(ids)!=len(set(ids)) or any(not q.isdigit() for q in ids):return 'INVALID_GROUP_IDS'
        if not source or source.get('shopify_product_id')!=ids[0] or source.get('shopify_variant_id')!=p.get('variant_id'):return 'INVALID_IMMUTABLE_IDS'
        status=p.get('status','').strip().upper()
        if status not in ('APPROVE','NOT_APPLICABLE','INVALID_VALUE','MISSING_OR_GENERIC_VALUE'):return 'WAITING_FOR_STAFF'
        value=str(p.get('confirmed_value','')).strip()
        if status!='NOT_APPLICABLE' and not valid_staff_value(value):return 'INVALID_VALUE'
        return 'VALID'
    if not source or source.get('shopify_product_id')!=p.get('product_id') or source.get('shopify_variant_id')!=p.get('variant_id'):
        return 'INVALID_IMMUTABLE_IDS'
    status=p.get('status','').strip().upper()
    if status not in ('APPROVE','NOT_APPLICABLE','INVALID_VALUE','MISSING_OR_GENERIC_VALUE'):return 'WAITING_FOR_STAFF'
    if status=='NOT_APPLICABLE':
        return 'VALID' if a=='PATTERN' else 'NA_NOT_ALLOWED_FOR_COLOR'
    value=str(p.get('confirmed_value','')).strip()
    if norm(value) in AMBIGUOUS:return 'MISSING_OR_GENERIC_VALUE'
    if not valid_staff_value(value):return 'INVALID_VALUE'
    # Staff-approved terminology is authoritative; syntax safety was checked above.
    return 'VALID'

def ingest(pending,rules,history,by_id):
    existing={r['rule_key']:r for r in rules if r.get('rule_key')}
    remaining=[];newrules=[];newhistory=[];counts={}
    stamp=datetime.datetime.now(datetime.timezone.utc).isoformat()
    for original in pending:
        p=dict(original);why=validate(p,by_id.get(p.get('item_id')))
        if why!='VALID':
            p['validation_message']='' if why=='WAITING_FOR_STAFF' else why
            remaining.append(p);counts[why]=counts.get(why,0)+1;continue
        a=p['attribute'].upper();status=p['status'].upper();key=key_of(p)
        value='NOT_APPLICABLE' if status=='NOT_APPLICABLE' else p['confirmed_value'].strip()
        if p.get('scope')=='PRODUCT_GROUP':
            keys=['PATTERN:PRODUCT:'+pid for pid in p['product_id'].split('|')]
            if any(existing.get(k) and norm(existing[k].get('confirmed_value'))!=norm(value) for k in keys):
                p['validation_message']='RULE_CONFLICT';remaining.append(p);counts['RULE_CONFLICT']=counts.get('RULE_CONFLICT',0)+1;continue
            for pid,k in zip(p['product_id'].split('|'),keys):
                if k not in existing:
                    rule={'rule_key':k,'attribute':'PATTERN','scope':'PRODUCT','item_id':'','product_id':pid,'confirmed_value':value,'source':'GOOGLE_SHEETS_STAFF_GROUP','approved_at':stamp}
                    existing[k]=rule;newrules.append(rule)
                if not any(h.get('rule_key')==k for h in history+newhistory):
                    newhistory.append({**p,'product_id':pid,'rule_key':k,'processed_at':stamp})
            counts['APPROVED']=counts.get('APPROVED',0)+1
            continue
        old=existing.get(key)
        if old and norm(old['confirmed_value'])!=norm(value):
            p['validation_message']='RULE_CONFLICT';remaining.append(p);counts['RULE_CONFLICT']=counts.get('RULE_CONFLICT',0)+1;continue
        if not old:
            rule={'rule_key':key,'attribute':a,'scope':p['scope'],'item_id':p['item_id'] if a=='COLOR' else '',
                  'product_id':p['product_id'] if a=='PATTERN' else '', 'confirmed_value':value,'source':'GOOGLE_SHEETS_STAFF','approved_at':stamp}
            existing[key]=rule;newrules.append(rule)
        if not any(h.get('rule_key')==key for h in history+newhistory):
            newhistory.append({**p,'rule_key':key,'processed_at':stamp})
        counts['APPROVED']=counts.get('APPROVED',0)+1
    return remaining,rules+newrules,history+newhistory,counts

def clear_stale_reason(row,attribute):
    old=[x.strip() for x in str(row.get('review_reason','')).split(';') if x.strip()]
    if attribute=='COLOR': remove=('color_missing_or_ambiguous','ambiguous_variant_color')
    else: remove=('pattern_not_explicit_in_title','pattern_not_explicit_in_title_or_description','pattern_description_requires_qa')
    row['review_reason']='; '.join(x for x in old if x not in remove)

def apply_rules(rows,rules):
    """Only update missing attributes. Does not erase any known approval."""
    lookup={r['rule_key']:r for r in rules if r.get('rule_key')}
    changed=0
    for row in rows:
        if row.get('shopify_status')!='SHOPIFY_VERIFIED':continue
        for a in ATTRIBUTES:
            if not is_missing(row,a):continue
            k=('COLOR:ITEM:'+row['id']) if a=='COLOR' else ('PATTERN:PRODUCT:'+row.get('shopify_product_id',''))
            rule=lookup.get(k)
            if not rule:continue
            v=rule['confirmed_value'];key=a.lower()
            if v=='NOT_APPLICABLE':
                row['pattern_qa']='STAFF_NOT_APPLICABLE';row['pattern_evidence']='GOOGLE_SHEETS_STAFF: NOT_APPLICABLE';clear_stale_reason(row,'PATTERN');changed+=1
            else:
                row['proposed_'+key]=v;row['approved_'+key]=v;row[key+'_qa']='STAFF_VERIFIED'
                row[key+'_evidence']='GOOGLE_SHEETS_STAFF: '+k;clear_stale_reason(row,a);changed+=1
    return changed

def auto_apply_verified_color(rows,evidence,trace=None):
    """A real Shopify Color option is authoritative. Never interpret artwork color."""
    changed=0
    if trace is None:trace={}
    for row in rows:
        if row.get('shopify_status')!='SHOPIFY_VERIFIED' or not is_missing(row,'COLOR'):continue
        e=evidence.get(row['id'],{})
        if e.get('evidence_status')!='VERIFIED' or str(e.get('product_id'))!=str(row.get('shopify_product_id')) or str(e.get('variant_id'))!=str(row.get('shopify_variant_id')):continue
        color=(e.get('selected_color') or '').strip()
        if not color or norm(color) in AMBIGUOUS or len(color)>70 or not SAFE_COLOR.fullmatch(color):continue
        # Only a verified exact Shopify variant Color option; preserve shade spelling.
        row['proposed_color']=color;row['approved_color']=color
        row['color_qa']='COLOR_SHOPIFY_VARIANT_REFETCH_VERIFIED'
        row['color_evidence']='SHOPIFY_VERIFIED_VARIANT_COLOR: '+color
        trace[(row['id'],'COLOR')]={'evidence_source':'VARIANT','evidence_text':'Color: '+color,'rule_id':'COLOR_EXACT_VARIANT_V1351'}
        clear_stale_reason(row,'COLOR')
        changed+=1
    return changed

def recompute_summaries(out,rows):
    out=Path(out)
    # Correct attribute counters; no misleading claim that an item with material is fully approved.
    counts={}
    for a in ('color','pattern'):
        counts['approved_'+a]=sum(bool(r.get('approved_'+a)) for r in rows)
        counts['proposed_'+a]=sum(bool(r.get('proposed_'+a)) for r in rows)
        counts['not_applicable_'+a]=sum(r.get(a+'_qa')=='STAFF_NOT_APPLICABLE' for r in rows)
    p=out/'summary.json'
    data=json.loads(p.read_text()) if p.exists() else {}
    data.update(counts);data['gmc_write']=False;data['color_pattern_sheet_sync']=True
    p.write_text(json.dumps(data,indent=2,ensure_ascii=False),encoding='utf-8')
    (out/'attribute_sheet_sync_summary.json').write_text(json.dumps(counts,indent=2),encoding='utf-8')

def save_audit(out,rows):
    path=Path(out)/'audit.csv'
    with path.open(encoding='utf-8-sig',newline='') as f:fields=csv.DictReader(f).fieldnames
    export_csv(path,rows,fields)
    for tab in ('approved_attributes','ready_for_qa','needs_review'):
        p=Path(out)/(tab+'.csv')
        if p.exists():
            subset=[r for r in rows if (any(r.get('approved_'+a) for a in ('color','pattern','material')))==(tab!='needs_review')]
            export_csv(p,subset,fields)

def append_only(sheet,tab,rows,fields):
    if not rows:return
    sheet.call('POST','/values/'+tab+'!A1:append?valueInputOption=RAW&insertDataOption=INSERT_ROWS',
               json={'values':[[str(r.get(k,'')) for k in fields] for r in rows]})

def reconcile_pending(sheet,tab,snapshot,desired,fields):
    """Non-destructive reconcile. Refuse stale snapshots instead of clearing sheet.

    Existing rows remain unchanged, including all concurrent staff-entered values.
    Deletes only rows that became approved, after exact preflight re-read.
    This is optimistic validation, not a cross-API atomic transaction.
    """
    latest=sheet.get_tab(tab,fields)
    if latest!=snapshot:
        raise RuntimeError('CONCURRENT_SHEET_CHANGE: '+tab+' changed since read; retry later. No pending rows changed.')
    def identity(r):
        return key_of(r)
    expected={identity(r):r for r in desired}
    old_keys=[identity(r) for r in snapshot]
    if len(set(old_keys))!=len(old_keys):raise ValueError('DUPLICATE_PENDING_KEYS '+tab)
    removal=[i+1 for i,r in enumerate(snapshot) if identity(r) not in expected] # row 1-index excluding header
    additions=[r for r in desired if identity(r) not in set(old_keys)]
    # Append first: a failure cannot lose unhandled work. Duplicates are prevented on next retry.
    append_only(sheet,tab,additions,fields)
    if removal:
        # Protect against employee changes between append and removal.
        actual=sheet.get_tab(tab,fields)
        if actual[:len(snapshot)]!=snapshot:
            raise RuntimeError('CONCURRENT_SHEET_CHANGE_AFTER_APPEND: '+tab+'; not deleting pending rows')
        meta=sheet.call('GET','?fields=sheets.properties(sheetId,title)')
        sid=next(x['properties']['sheetId'] for x in meta['sheets'] if x['properties']['title']==tab)
        requests=[{'deleteDimension':{'range':{'sheetId':sid,'dimension':'ROWS','startIndex':i,'endIndex':i+1}}} for i in sorted(removal,reverse=True)]
        sheet.call('POST',':batchUpdate',json={'requests':requests})

def init_tabs(sheet):
    d=sheet.call('GET','?fields=sheets.properties.title')
    have={x['properties']['title'] for x in d.get('sheets',[])}
    missing=[name for name in TAB_NAMES if name not in have]
    if missing:sheet.call('POST',':batchUpdate',json={'requests':[{'addSheet':{'properties':{'title':t}}} for t in missing]})
    # Only initialize blank new sheets. Do not overwrite existing employee edits.
    for t in missing:
        fields=PENDING_FIELDS if t.startswith('Pending_') else RULE_FIELDS if t==TAB_RULES else HISTORY_FIELDS
        sheet.set_tab(t,[],fields)

def configure_employee_tab_visibility(sheet):
    """Keep three employee tabs visible; preserve legacy/admin tables (hidden, never deleted)."""
    info=sheet.call('GET','?fields=sheets.properties(sheetId,title,hidden)')
    visible={'Pending_Material','Pending_Color','Pending_Pattern'}
    internal={'Approved_Rules','History','Approved_Attributes','Attribute_History',
              'Review_Material_Product','Review_Pattern_Queue'}
    sheets=[x['properties'] for x in info.get('sheets',[])]
    requests=[]
    for entry in sheets:
        title=entry['title']
        target=True if title in internal else False if title in visible else None
        if target is not None and bool(entry.get('hidden',False))!=target:
            requests.append({'updateSheetProperties':{
                'properties':{'sheetId':entry['sheetId'],'hidden':target},
                'fields':'hidden'}})
    if requests:
        # Unhide employee tabs first; Sheets requires at least one visible tab.
        requests.sort(key=lambda r: r['updateSheetProperties']['properties']['hidden'])
        sheet.call('POST',':batchUpdate',json={'requests':requests})

def ensure_attribute_status_dropdowns(sheet):
    """Upgrade existing live employee status dropdowns without rewriting cell values.

    Column N is status (zero-based index 13) in both Color and Pattern.
    Pattern permits NOT_APPLICABLE; Color deliberately does not.
    """
    metadata=sheet.call('GET','?fields=sheets(properties(sheetId,title,gridProperties(rowCount)))')
    matched={p['title']:p for x in metadata.get('sheets',[])
             for p in [x.get('properties',{})] if p.get('title') in TAB_PENDING.values()}
    missing=set(TAB_PENDING.values())-set(matched)
    if missing:raise ValueError('Missing employee status tab(s): '+','.join(sorted(missing)))
    requests=[]
    for attribute,tab in TAB_PENDING.items():
        p=matched[tab];count=int(p.get('gridProperties',{}).get('rowCount',0))
        if count<2:raise ValueError('Invalid grid size: '+tab)
        choices=['PENDING','APPROVE']+(['NOT_APPLICABLE'] if attribute=='PATTERN' else [])
        requests.append({'setDataValidation':{
            'range':{'sheetId':p['sheetId'],'startRowIndex':1,'endRowIndex':count,
                     'startColumnIndex':13,'endColumnIndex':14},
            'rule':{'condition':{'type':'ONE_OF_LIST','values':[
                {'userEnteredValue':v} for v in choices]},
                    'strict':True,'showCustomUi':True}}})
    sheet.call('POST',':batchUpdate',json={'requests':requests})

def sync(out,sheet_id=None,local=False):
    out=Path(out);audit=out/'audit.csv'
    rows=load_csv(audit);by_id={r['id']:r for r in rows}
    if len(by_id)!=len(rows):raise ValueError('Duplicate offer IDs in audit')
    if local:
        def read(name):return load_csv(out/(name+'.csv')) if (out/(name+'.csv')).exists() else []
        def write(name,vals,cols):export_csv(out/(name+'.csv'),vals,cols)
    else:
        sheet=GoogleSheets(sheet_id or os.environ.get('MATERIAL_SHEET_ID') or os.environ['ATTRIBUTE_SHEET_ID'])
        init_tabs(sheet)
        configure_employee_tab_visibility(sheet)
        ensure_attribute_status_dropdowns(sheet)
        def read(name):return sheet.get_tab(name,PENDING_FIELDS if name.startswith('Pending_') else RULE_FIELDS if name==TAB_RULES else HISTORY_FIELDS)
        def write(name,vals,cols):sheet.set_tab(name,vals,cols)
    rules=read(TAB_RULES);hist=read(TAB_HISTORY)
    original_rules=list(rules);original_hist=list(hist)
    rest={};snapshots={};stats={};all_new=[]
    for a in ATTRIBUTES:
        tab=TAB_PENDING[a]
        old=read(tab)
        snapshots[a]=old
        # Validate IDs against immutable source before writing any rule.
        for p in old:
            if p.get('item_id') not in by_id:raise ValueError('Unknown pending item ID: '+p.get('item_id',''))
        if a=='PATTERN':
            from pattern_group_queue import group_records
            # Rebuild current group memberships from immutable product rows, not staff-edited group cells.
            original_products=build_pending(rows,'PATTERN',[],rules,evidence_map(out))
            expected={x['product_id']:x for x in original_products if x.get('scope')=='PRODUCT_GROUP'}
            for p in old:
                if p.get('scope')=='PRODUCT_GROUP' and p.get('status','').upper() in ('APPROVE','NOT_APPLICABLE','INVALID_VALUE','MISSING_OR_GENERIC_VALUE'):
                    canonical=expected.get(p.get('product_id'))
                    if not canonical:
                        # Crash recovery: product rules may have been appended before the queue row was removed.
                        ids=p.get('product_id','').split('|')
                        val='NOT_APPLICABLE' if p.get('status','').upper()=='NOT_APPLICABLE' else str(p.get('confirmed_value','')).strip()
                        stored={r.get('rule_key'):r for r in rules}
                        complete=bool(val and len(ids)>1 and len(ids)==len(set(ids))) and all(
                            stored.get('PATTERN:PRODUCT:'+pid) and
                            norm(stored['PATTERN:PRODUCT:'+pid].get('confirmed_value'))==norm(val)
                            for pid in ids)
                        if not complete:raise ValueError('PATTERN_GROUP_CHANGED: '+p.get('product_id',''))
                    elif canonical.get('product_title')!=p.get('product_title') or canonical.get('item_id')!=p.get('item_id'):
                        raise ValueError('PATTERN_GROUP_CHANGED: '+p.get('product_id',''))
        tail,rules,hist,count=ingest(old,rules,hist,by_id)
        rest[a]=tail;stats[a]={'pending_before':len(old),**count}
    # Persist rules and history before removing pending rows. Retry idempotently.
    if local:
        write(TAB_RULES,rules,RULE_FIELDS);write(TAB_HISTORY,hist,HISTORY_FIELDS)
    else:
        # Append-only durable approvals. Reject concurrent approvals before append.
        if sheet.get_tab(TAB_RULES,RULE_FIELDS)!=original_rules or sheet.get_tab(TAB_HISTORY,HISTORY_FIELDS)!=original_hist:
            raise RuntimeError('CONCURRENT_RULE_CHANGE: retry sync; no overwrites')
        append_only(sheet,TAB_RULES,rules[len(original_rules):],RULE_FIELDS)
        append_only(sheet,TAB_HISTORY,hist[len(original_hist):],HISTORY_FIELDS)

    export_csv(out/'sheet_approved_attribute_rules.csv',rules,RULE_FIELDS)
    evidence=evidence_map(out)
    source_repair=reconcile_legacy_pattern_source(rows,evidence)
    export_csv(out/'legacy_pattern_source_reconciliation.csv',source_repair,
               ['item_id','previous_qa','decision','expected_pattern','shopify_title','shopify_evidence_verified'])
    prior={(r['id'],a):r.get('approved_'+a,'') for r in rows for a in ('color','pattern')}
    trace={}
    auto_count=auto_apply_verified_color(rows,evidence,trace)
    strict_count=strict_auto_candidates(rows,evidence,trace)
    title_count,title_decisions=apply_title_color(rows,evidence,trace)
    fallback_count,pattern_decisions=apply_pattern_fallback(rows,evidence,trace)
    export_csv(out/'pattern_title_description_decisions.csv',pattern_decisions,['item_id','decision','pattern','source','evidence_text'])
    export_csv(out/'color_title_rule_decisions.csv',
        [{'item_id':a,'approved_color':b,'decision':c,'title_evidence':d} for a,b,c,d in title_decisions],
        ['item_id','approved_color','decision','title_evidence'])
    new_count=apply_rules(rows,rules)
    changes=[{'item_id':r['id'],'attribute':a.upper(),'previous':prior[(r['id'],a)],
              'new_value':r.get('approved_'+a,''),'qa_status':r.get(a+'_qa',''),'evidence':r.get(a+'_evidence',''),
              **trace.get((r['id'],a.upper()),{'evidence_source':'PREEXISTING_OR_STAFF','evidence_text':r.get(a+'_evidence',''),'rule_id':'EXTERNAL_RULE'})}
             for r in rows for a in ('color','pattern')
             if not prior[(r['id'],a)] and r.get('approved_'+a)]
    validate_auto_evidence(rows,changes)
    export_csv(out/'attribute_auto_approval_evidence.csv',changes,
               ['item_id','attribute','previous','new_value','qa_status','evidence','evidence_source','evidence_text','rule_id'])
    save_audit(out,rows);recompute_summaries(out,rows)
    # Material sync runs first in this workflow and exports the rule snapshot from
    # the durable Google Sheets Approved_Rules tab. Do not silently report zero
    # rules when the persisted snapshot is missing or has unexpected columns.
    from staff_learning import read_material_rules_snapshot
    material_rules=read_material_rules_snapshot(out)
    learned=learning_report(out,rows,rules,material_rules)
    for a in ATTRIBUTES:
        newly=build_pending(rows,a,rest[a],rules,evidence,learned=learned)
        if local:write(TAB_PENDING[a],newly,PENDING_FIELDS)
        else:reconcile_pending(sheet,TAB_PENDING[a],snapshots[a],newly,PENDING_FIELDS)
        stats[a]['pending_after']=len(newly)
    stats.update({'rules_total':len(rules),'applied_staff_updates':new_count,'auto_verified_variant_colors':auto_count,'auto_verified_title_colors':title_count,'auto_verified_pattern_fallback':fallback_count,'auto_verified_explicit_description':strict_count,'evidence_cached':len(evidence),'newly_approved_attributes':len(changes),
                  'legacy_pattern_source_reconciled':sum(x['decision']=='REPAIRED_LABEL_WITH_SHOPIFY_TITLE' for x in source_repair),
                  'legacy_pattern_source_quarantined':sum(x['decision']=='QUARANTINED_UNVERIFIED_TITLE_SOURCE' for x in source_repair),
                  'still_waiting_shopify_check':{a:sum(is_missing(r,a) and r.get('shopify_status')=='SHOPIFY_VERIFIED' and r['id'] not in evidence for r in rows) for a in ATTRIBUTES},'gmc_write':False})
    (out/'attribute_sheet_sync_summary.json').write_text(json.dumps(stats,indent=2),encoding='utf-8')
    return stats

if __name__=='__main__':
    ap=argparse.ArgumentParser();ap.add_argument('--out',default='out');ap.add_argument('--sheet-id');ap.add_argument('--local',action='store_true')
    args=ap.parse_args();print(json.dumps(sync(args.out,args.sheet_id,args.local),indent=2))

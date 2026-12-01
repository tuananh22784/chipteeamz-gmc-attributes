"""Conservative, reversible Pattern review queue grouped by verified design hints.

Does not infer a shared design from a shared SKU alone. Staff must explicitly
approve the exact Product ID membership shown in a group. Produces PRODUCT
scoped rules, never a global SKU rule. No GMC writes.
"""
from __future__ import annotations
import argparse,csv,datetime,hashlib,json,re
from collections import defaultdict
from pathlib import Path
from attribute_sheet_sync import GoogleSheets,append_only,RULE_FIELDS,HISTORY_FIELDS,PENDING_FIELDS,SAFE_PATTERN,AMBIGUOUS,norm
from material_sheet_sync import load_csv,export_csv

TAB='Review_Pattern_Queue'
# Owner requested separate staff review for these codes; do not cross-merge products.
STAFF_REVIEW_ONLY_CODES={'NBT914'}
FIELDS=['group_id','design_code','product_count','product_ids','example_titles','item_ids','scope','confirmed_value','staff_note','status','validation_message']
CODE=re.compile(r'(?<![A-Za-z0-9])([A-Za-z]{2,6}\d{3,6})(?!\d)')
STOP={'shirt','shirts','polo','jersey','jerseys','sleeve','sleeves','long','short','men','mens','women','womens','woman','man','custom','personalized','for','the','and','in','with','size','upf','shirt','tshirt','tee','hoodie','zip','quarter','bowling','fishing','hunting','golf','darts','billiard','billiards','biker','design','team','ladies','kids','kid','blue','red','green','black','white','pink','yellow','purple','navy','grey','gray'}

def design_codes(title):
    return sorted(set(m.upper() for m in CODE.findall(title or '')))

def title_tokens(title):
    s=CODE.sub(' ',title or '')
    return {w for w in re.findall(r'[a-z]{3,}',s.casefold()) if w not in STOP}

def similar(a,b):
    # Exact normalized product titles under the SAME design code are strong
    # evidence even when only one descriptive artwork token survives STOP.
    def base_title(t):
        # GMC titles sometimes append ", <variant options>" after the design code.
        # Compare only up to the last explicit design code for exact-title grouping.
        t=t or ""
        codes=list(CODE.finditer(t))
        if codes:
            t=t[:codes[-1].end()]
        return re.sub(r"\s+", " ", t.casefold()).strip()
    a_norm=base_title(a)
    b_norm=base_title(b)
    if a_norm and a_norm==b_norm:
        return True
    x,y=title_tokens(a),title_tokens(b)
    return len(x&y)>=2 and len(x&y)/max(1,len(x|y))>=0.30

MERCHANT_ITEM_ID = re.compile(r'^shopify_([A-Za-z]{2})_([0-9]+)_([0-9]+)$', re.I)


def canonical_pattern_product_id(row):
    """Canonical Shopify PRODUCT id, never the full GMC item or variant id.

    A GMC item is shopify_{country}_{product_id}_{variant_id}. When both
    Shopify columns and the item ID exist, they must agree; fail closed.
    """
    item = str(row.get('item_id', '')).strip()
    raw_pid = str(row.get('product_id', '')).strip()
    raw_vid = str(row.get('variant_id', '')).strip()
    parsed_item = MERCHANT_ITEM_ID.fullmatch(item)
    parsed_pid = MERCHANT_ITEM_ID.fullmatch(raw_pid)
    if item.startswith('shopify_') and not parsed_item:
        raise ValueError('INVALID_MERCHANT_ITEM_ID ' + item)
    if raw_pid.startswith('shopify_') and not parsed_pid:
        raise ValueError('INVALID_PRODUCT_ID ' + raw_pid)
    pid = parsed_pid.group(2) if parsed_pid else raw_pid
    if parsed_item:
        item_pid, item_vid = parsed_item.group(2), parsed_item.group(3)
        if pid and pid != item_pid:
            raise ValueError('MERCHANT_PRODUCT_ID_MISMATCH ' + item)
        if raw_vid and raw_vid != item_vid:
            raise ValueError('MERCHANT_VARIANT_ID_MISMATCH ' + item)
        pid = item_pid
    if not pid or not pid.isdigit():
        raise ValueError('MISSING_OR_INVALID_SHOPIFY_PRODUCT_ID ' + item)
    return pid


def normalized_pattern_pending(pending):
    """Normalize all queue IDs before grouping or issuing PRODUCT-scoped rules."""
    rows = []
    for row in pending:
        if row.get('attribute', 'PATTERN') != 'PATTERN':
            continue
        new = dict(row)
        new['product_id'] = canonical_pattern_product_id(new)
        rows.append(new)
    return rows


def group_records(pending):
    """Each product is in exactly one group, even with multiple variants.

    Cross-product merges require a single common design code, pairwise title
    similarity and no conflicting filled suggested values. Otherwise separate.
    """
    byprod={}
    for p in normalized_pattern_pending(pending):
        pid=p['product_id']
        if not pid:continue
        if pid in byprod:
            # Existing duplicate variants: prefer employee edited row.
            if p.get('status','').upper()=='APPROVE':byprod[pid]=p
        else:byprod[pid]=p
    bycode=defaultdict(list)
    for pid,r in byprod.items():
        codes=design_codes(r.get('product_title',''))
        if len(codes)==1 and codes[0] not in STAFF_REVIEW_ONLY_CODES:bycode[codes[0]].append(pid)
    claimed=set();groups=[]
    for code in sorted(bycode):
        ps=sorted(bycode[code]);clusters=[]
        for pid in ps:
            r=byprod[pid]
            placed=False
            for cluster in clusters:
                if all(similar(r.get('product_title',''),byprod[m].get('product_title','')) for m in cluster):
                    cluster.append(pid);placed=True;break
            if not placed:clusters.append([pid])
        for c in clusters:
            if len(c)<2:continue
            if len({norm(byprod[pid].get('suggested_value')) for pid in c if byprod[pid].get('suggested_value')})>1:continue
            claimed.update(c)
            groups.append((code,c))
    groups.extend(('',[pid]) for pid in sorted(byprod) if pid not in claimed)
    result=[]
    for code,ids in groups:
        ids=sorted(ids)
        gid='PATTERN:GROUP:'+hashlib.sha256(('|'.join(ids)).encode()).hexdigest()[:20]
        rs=[byprod[x] for x in ids]
        vals={r.get('suggested_value','').strip() for r in rs if r.get('suggested_value','').strip()}
        result.append({'group_id':gid,'design_code':code if len(ids)>1 else (design_codes(rs[0].get('product_title','')) or [''])[0],
             'product_count':str(len(ids)),'product_ids':'|'.join(ids),
             'example_titles':' || '.join(f"{p}: {r.get('product_title','')[:140]}" for p,r in zip(ids,rs))[:24000],
             'item_ids':'|'.join(r.get('item_id','') for r in rs),'scope':'PRODUCT',
             'confirmed_value':'','staff_note':'','status':'PENDING','validation_message':'',
             'suggested':next(iter(vals),'') if len(vals)==1 else ''})
    result.sort(key=lambda x:(-int(x['product_count']),x['design_code'],x['group_id']))
    return result

def process_group_approvals(existing,desired,product_rows,rule_rows,hist_rows):
    """Require immutable exact group membership and product-level audit IDs.
    Fail closed on conflicts. Returns queue + append-only rule/history deltas.
    """
    desired_map={g['group_id']:g for g in desired}
    if len(desired_map)!=len(desired):raise ValueError('DUPLICATE_DESIRED_GROUP_KEYS')
    seen_existing=[g.get('group_id','') for g in existing]
    if len(set(seen_existing))!=len(seen_existing):raise ValueError('DUPLICATE_EXISTING_GROUP_KEYS')
    rules={r['rule_key']:r for r in rule_rows if r.get('rule_key')}
    new_rules=[];new_hist=[];done=set();now=datetime.datetime.now(datetime.timezone.utc).isoformat()
    for o in existing:
        key=o.get('group_id','');wanted=desired_map.get(key)
        if not wanted:
            # Durable approval may already have been saved before the queue was
            # cleaned up (e.g. GitHub workflow interrupted). Only remove the
            # orphaned review if ALL exact product rules exist, have the same
            # value and originate from this grouped approval workflow. History
            # repair is handled separately by recover_group_history().
            state=o.get('status','').strip().upper()
            val=('NOT_APPLICABLE' if state=='NOT_APPLICABLE'
                 else str(o.get('confirmed_value','')).strip())
            ids=str(o.get('product_ids','')).split('|')
            if (state in ('APPROVE','NOT_APPLICABLE') and val and ids
                and len(ids)==len(set(ids))==int(o.get('product_count') or 0)
                and all(pid.isdigit() and
                        (rule:=rules.get('PATTERN:PRODUCT:'+pid)) and
                        rule.get('source')=='GOOGLE_SHEETS_DESIGN_GROUP' and
                        norm(rule.get('confirmed_value'))==norm(val)
                        for pid in ids)):
                done.add(key)
            continue
        for f in ('product_ids','product_count','design_code','scope'):
            if str(o.get(f,''))!=str(wanted.get(f,'')):
                raise ValueError('GROUP_MEMBERSHIP_CHANGED '+key)
        state=o.get('status','').strip().upper()
        if state not in ('APPROVE','NOT_APPLICABLE'):continue
        if str(o.get('example_titles',''))!=str(wanted.get('example_titles','')):
            raise ValueError('GROUP_ARTWORK_TITLE_CHANGED '+key)
        val='NOT_APPLICABLE' if state=='NOT_APPLICABLE' else o.get('confirmed_value','').strip()
        if val!='NOT_APPLICABLE' and (norm(val) in AMBIGUOUS or not SAFE_PATTERN.fullmatch(val)):
            raise ValueError('INVALID_GROUP_PATTERN '+key)
        ids=o['product_ids'].split('|')
        if len(ids)!=len(set(ids)) or len(ids)!=int(o['product_count']):raise ValueError('INVALID_GROUP_IDS '+key)
        # Never create global design-level rules. Exact matching PRODUCT rules only.
        for pid in ids:
            if pid not in product_rows:raise ValueError('UNKNOWN_PRODUCT '+pid)
            k='PATTERN:PRODUCT:'+pid
            previous=rules.get(k)
            if previous and norm(previous.get('confirmed_value'))!=norm(val):raise ValueError('STAFF_RULE_CONFLICT '+k)
        for pid in ids:
            k='PATTERN:PRODUCT:'+pid
            exemplar=product_rows[pid]
            if k not in rules:
                rule={'rule_key':k,'attribute':'PATTERN','scope':'PRODUCT','item_id':'','product_id':pid,
                      'confirmed_value':val,'source':'GOOGLE_SHEETS_DESIGN_GROUP','approved_at':now}
                rules[k]=rule;new_rules.append(rule)
            # A retry after a crash between Approved_Attributes and History writes
            # must restore missing history even when the rule is already present.
            if not any(h.get('rule_key')==k for h in hist_rows+new_hist):
                hist={f:exemplar.get(f,'') for f in PENDING_FIELDS}
                hist.update({'status':state,'confirmed_value':val,'staff_note':o.get('staff_note',''),
                             'rule_key':k,'processed_at':now})
                new_hist.append(hist)
        done.add(key)
    remaining=[]
    for o in existing:
        if o.get('group_id') not in desired_map and o.get('group_id') not in done and (o.get('confirmed_value') or o.get('staff_note') or o.get('status','').upper() in ('APPROVE','NOT_APPLICABLE')):
            stale=dict(o);stale['status']='STALE_REVIEW';stale['validation_message']='GROUP_MEMBERSHIP_CHANGED; no rules written'
            remaining.append(stale)
    for g in desired:
        old=next((x for x in existing if x.get('group_id')==g['group_id']),None)
        if g['group_id'] in done:continue
        if old:
            for f in ('confirmed_value','staff_note','status','validation_message'):g[f]=old.get(f,'')
        remaining.append(g)
    return remaining,new_rules,new_hist,len(done)

def recover_group_history(rule_rows,hist_rows,pending_rows):
    """Repair interrupted Sheets sync: a group rule was appended but its
    corresponding History row was not. Use the durable rule as authority.
    Never recreate a rule or change the approved material/pattern value.
    """
    seen={h.get('rule_key') for h in hist_rows if h.get('rule_key')}
    byproduct={str(p['product_id']):p for p in normalized_pattern_pending(pending_rows)}
    repairs=[]
    now=datetime.datetime.now(datetime.timezone.utc).isoformat()
    for rule in rule_rows:
        key=rule.get('rule_key','')
        if rule.get('source')!='GOOGLE_SHEETS_DESIGN_GROUP' or key in seen:
            continue
        if rule.get('attribute')!='PATTERN' or rule.get('scope')!='PRODUCT':
            raise ValueError('INVALID_DURABLE_GROUP_RULE '+key)
        pid=str(rule.get('product_id',''))
        if key!='PATTERN:PRODUCT:'+pid or not pid.isdigit():
            raise ValueError('INVALID_DURABLE_GROUP_RULE '+key)
        exemplar=byproduct.get(pid,{})
        row={f:exemplar.get(f,'') for f in PENDING_FIELDS}
        val=rule.get('confirmed_value','')
        row.update({'product_id':pid,'attribute':'PATTERN','scope':'PRODUCT',
                    'confirmed_value':val,'status':'NOT_APPLICABLE' if val=='NOT_APPLICABLE' else 'APPROVE',
                    'staff_note':(str(row.get('staff_note',''))+' [RECOVERED_FROM_APPROVED_RULE]').strip(),
                    'rule_key':key,'processed_at':now})
        repairs.append(row);seen.add(key)
    return repairs

def run(out,local=False,sheet_id=None):
    out=Path(out); pending_path=out/'Pending_Pattern.csv'
    if local:
        pending=load_csv(pending_path) if pending_path.exists() else []
        rules=load_csv(out/'Approved_Attributes.csv') if (out/'Approved_Attributes.csv').exists() else []
        hist=load_csv(out/'Attribute_History.csv') if (out/'Attribute_History.csv').exists() else []
        previous=load_csv(out/(TAB+'.csv')) if (out/(TAB+'.csv')).exists() else []
        sheet=None
    else:
        import os
        sheet=GoogleSheets(sheet_id or os.environ['MATERIAL_SHEET_ID'])
        titles={s['properties']['title'] for s in sheet.call('GET','?fields=sheets.properties.title').get('sheets',[])}
        if TAB not in titles:
            sheet.call('POST',':batchUpdate',json={'requests':[{'addSheet':{'properties':{'title':TAB}}}]})
            sheet.set_tab(TAB,[],FIELDS)
        pending=sheet.get_tab('Pending_Pattern',PENDING_FIELDS)
        rules=sheet.get_tab('Approved_Attributes',RULE_FIELDS)
        hist=sheet.get_tab('Attribute_History',HISTORY_FIELDS)
        previous=sheet.get_tab(TAB,FIELDS)
    covered={str(x.get('product_id')) for x in rules if x.get('attribute')=='PATTERN' and x.get('scope')=='PRODUCT' and x.get('product_id')}
    normalized=normalized_pattern_pending(pending)
    wanted=group_records([p for p in normalized if p['product_id'] not in covered])
    bypid={p['product_id']:p for p in normalized}
    remaining,new_rules,newhist,approved=process_group_approvals(previous,wanted,bypid,rules,hist)
    recovered_hist=recover_group_history(rules,hist+newhist,normalized)
    newhist.extend(recovered_hist)
    if local:
        export_csv(out/(TAB+'.csv'),remaining,FIELDS)
        export_csv(out/'Approved_Attributes.csv',rules+new_rules,RULE_FIELDS)
        export_csv(out/'Attribute_History.csv',hist+newhist,HISTORY_FIELDS)
    else:
        # Preflight prevents overwriting any staff edits. Append rules first;
        # group disappears only after approvals are durable.
        if sheet.get_tab(TAB,FIELDS)!=previous or sheet.get_tab('Pending_Pattern',PENDING_FIELDS)!=pending:
            raise RuntimeError('CONCURRENT_GROUP_OR_PENDING_CHANGE')
        if sheet.get_tab('Approved_Attributes',RULE_FIELDS)!=rules or sheet.get_tab('Attribute_History',HISTORY_FIELDS)!=hist:
            raise RuntimeError('CONCURRENT_APPROVAL_CHANGE')
        append_only(sheet,'Approved_Attributes',new_rules,RULE_FIELDS)
        append_only(sheet,'Attribute_History',newhist,HISTORY_FIELDS)
        reconcile_groups(sheet,previous,remaining)
    summary={'pending_product_rows':len(pending),'review_groups':len(remaining),
             'multi_product_groups':sum(int(g['product_count'])>1 for g in remaining),
             'products_in_multi_product_groups':sum(int(g['product_count']) for g in remaining if int(g['product_count'])>1),
             'redundant_review_rows_saved':len(pending)-len(remaining),
             'approved_groups_this_run':approved,'product_rules_created':len(new_rules), 'history_rows_recovered':len(recovered_hist), 'gmc_write':False}
    (out/'pattern_group_review_summary.json').write_text(json.dumps(summary,indent=2,ensure_ascii=False),encoding='utf-8')
    return summary

def reconcile_groups(sheet,before,after):
    """Do not overwrite existing staff cells. Append new, delete obsolete after re-read."""
    if sheet.get_tab(TAB,FIELDS)!=before:raise RuntimeError('CONCURRENT_GROUP_EDIT')
    keys={x['group_id'] for x in before};target={x['group_id'] for x in after}
    if len(keys)!=len(before):raise ValueError('DUPLICATE_GROUP_KEYS')
    additions=[x for x in after if x['group_id'] not in keys]
    append_only(sheet,TAB,additions,FIELDS)
    removals=[i+1 for i,x in enumerate(before) if x['group_id'] not in target]
    if removals:
        if sheet.get_tab(TAB,FIELDS)[:len(before)]!=before:raise RuntimeError('CONCURRENT_GROUP_EDIT_AFTER_APPEND')
        meta=sheet.call('GET','?fields=sheets.properties(sheetId,title)')
        sid=next(x['properties']['sheetId'] for x in meta['sheets'] if x['properties']['title']==TAB)
        sheet.call('POST',':batchUpdate',json={'requests':[{'deleteDimension':{'range':{'sheetId':sid,'dimension':'ROWS','startIndex':i,'endIndex':i+1}}} for i in sorted(removals,reverse=True)]})

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--out',default='out');p.add_argument('--local',action='store_true');p.add_argument('--sheet-id')
    a=p.parse_args();print(json.dumps(run(a.out,a.local,a.sheet_id),indent=2))

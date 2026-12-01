"""Staff-confirmed MATERIAL groups for variants of one verified Shopify product.

Never infers material from Product ID. Only creates ITEM-scoped rules for the
exact list of variants that staff explicitly confirms have identical material.
No GMC writes. Existing Material/Color/Pattern rules are unchanged.
"""
from __future__ import annotations
import argparse,csv,datetime,hashlib,json,re
from collections import defaultdict
from pathlib import Path
from material_sheet_sync import (GoogleSheets, PENDING_FIELDS, RULE_FIELDS,HISTORY_FIELDS,
    load_csv,export_csv,normalize_material,ingest,build_pending,reconcile_material_pending)

TAB='Review_Material_Product'
FIELDS=['group_id','shopify_product_id','variant_count','item_ids','variant_styles','example_titles',
        'same_material_verified','confirmed_style','confirmed_material','staff_note','status','validation_message']
ID_RE=re.compile(r'^shopify_[A-Za-z]{2}_(\d+)_(\d+)$')

def canonical(p):
    m=ID_RE.fullmatch(str(p.get('item_id','')))
    if not m:raise ValueError('INVALID_GMC_ITEM_ID: '+str(p.get('item_id')))
    pid,vid=m.groups()
    if pid!=str(p.get('shopify_product_id','')) or vid!=str(p.get('shopify_variant_id','')):
        raise ValueError('PRODUCT_VARIANT_ID_MISMATCH: '+str(p.get('item_id')))
    return pid

def material_candidates(pending,audit_rows):
    """Eligible if *all audited variants* are still material-pending,
    have no approved/current material and no conflicting resolved style.
    This does not claim to cover variants not in this 4,500-item audit.
    """
    by_id={r['id']:r for r in audit_rows}
    pending_by_pid=defaultdict(list)
    for p in pending:
        pid=canonical(p)
        if p.get('status','').upper() in ('RULE_CONFLICT','INVALID_MATERIAL'):
            continue
        a=by_id.get(p['item_id'])
        if not a or a.get('shopify_status')!='SHOPIFY_VERIFIED' or a.get('approved_material') or a.get('current_material'):
            continue
        pending_by_pid[pid].append(p)
    audit_by_pid=defaultdict(list)
    for a in audit_rows:
        pid=str(a.get('shopify_product_id',''))
        if pid:audit_by_pid[pid].append(a)
    groups=[]
    for pid,items in sorted(pending_by_pid.items()):
        if len(items)<2:continue
        items=sorted(items,key=lambda r:r['item_id'])
        ids=[r['item_id'] for r in items]
        if len(ids)!=len(set(ids)):raise ValueError('DUPLICATE_PENDING_ITEM_ID '+pid)
        siblings=audit_by_pid[pid]
        # Prevent claiming entire product coverage when an audited sibling isn't pending.
        if set(ids)!={s['id'] for s in siblings}:continue
        styles={re.sub(r'\s+',' ',(r.get('resolved_style') or '').strip()).casefold() for r in items}
        # Different recognized styles imply potentially different fabrics; no grouping.
        if len(styles)>1:continue
        if any(r.get('scope','ITEM').strip().upper()!='ITEM' for r in items):continue
        gid='MATERIAL:PRODUCT:'+pid+':'+hashlib.sha256('|'.join(ids).encode()).hexdigest()[:14]
        groups.append({'group_id':gid,'shopify_product_id':pid,'variant_count':str(len(ids)),
            'item_ids':'|'.join(ids),'variant_styles':'|'.join(r.get('resolved_style','') for r in items),
            'example_titles':' || '.join(r.get('product_title','')[:180] for r in items)[:24000],
            'same_material_verified':'','confirmed_style':'','confirmed_material':'',
            'staff_note':'','status':'PENDING','validation_message':''})
    return groups

def process_reviews(existing,desired,pending,approved,history):
    """Pure operation, returns queue, new rules/history and remaining material pending.
    Require explicit YES and product/item membership match. Fail closed.
    """
    bygid={g['group_id']:g for g in desired}
    if len(bygid)!=len(desired):raise ValueError('DUPLICATE_GENERATED_MATERIAL_GROUP')
    if len({g['group_id'] for g in existing})!=len(existing):raise ValueError('DUPLICATE_EXISTING_MATERIAL_GROUP')
    pbyid={p['item_id']:p for p in pending}
    rule_keys=[r.get('rule_key','') for r in approved]
    if len(rule_keys)!=len(set(rule_keys)):
        raise ValueError('DUPLICATE_APPROVED_MATERIAL_RULE_KEYS')
    existingrules={r['rule_key']:r for r in approved}
    updated_rules=list(approved);updated_hist=list(history);done=set();stats={'approved_groups':0,'new_item_rules':0,'blocked_groups':0}
    remaining_groups=[]
    for o in existing:
        gid=o.get('group_id','');reference=bygid.get(gid)
        status=o.get('status','').strip().upper()
        if not reference:
            # Crash recovery: rules may have been stored and the Material audit
            # rebuilt, removing Pending entries before the review tab was cleared.
            # In this case verify EVERY item-specific rule, repair missing
            # history, then safely drop the already-handled group.
            if status=='APPROVE' and o.get('same_material_verified','').strip().upper()=='YES':
                material=normalize_material(o.get('confirmed_material'))
                style=str(o.get('confirmed_style','')).strip()
                items=o.get('item_ids','').split('|')
                if (material and style and len(items)>=2 and len(items)==len(set(items))
                        and len(items)==int(o.get('variant_count') or 0)
                        and all(ID_RE.fullmatch(item) and ID_RE.fullmatch(item).group(1)==o.get('shopify_product_id') for item in items)
                        and all(('ITEM:'+item) in existingrules
                                and existingrules['ITEM:'+item].get('confirmed_material','').casefold()==material.casefold()
                                and existingrules['ITEM:'+item].get('confirmed_style','').casefold()==style.casefold() for item in items)):
                    stamp=datetime.datetime.now(datetime.timezone.utc).isoformat()
                    for item in items:
                        key='ITEM:'+item
                        if not any(h.get('rule_key')==key and h.get('item_id')==item for h in updated_hist):
                            updated_hist.append({'item_id':item,'shopify_product_id':o.get('shopify_product_id',''),
                                'shopify_variant_id':ID_RE.fullmatch(item).group(2),
                                'confirmed_style':style,'confirmed_material':material,'scope':'ITEM',
                                'status':'APPROVE','staff_note':o.get('staff_note',''),
                                'rule_key':key,'processed_at':stamp})
                    stats['approved_groups']+=1
                    continue
            # Never discard employee work when the underlying pending/audit
            # membership changes, even if the employee has not clicked APPROVE.
            if (status not in ('', 'PENDING') or o.get('confirmed_style') or
                    o.get('confirmed_material') or o.get('same_material_verified') or
                    o.get('staff_note')):
                r=dict(o);r['status']='STALE_REVIEW'
                r['validation_message']='GROUP_MEMBERSHIP_OR_AUDIT_CHANGED; manual check'
                remaining_groups.append(r)
            continue
        for key in ('shopify_product_id','variant_count','item_ids','variant_styles','example_titles'):
            if str(o.get(key,''))!=str(reference.get(key,'')):
                raise ValueError('MATERIAL_GROUP_IDENTITY_CHANGED '+gid)
        if status!='APPROVE':
            r=dict(reference)
            for k in ('same_material_verified','confirmed_style','confirmed_material','staff_note','status','validation_message'):
                r[k]=o.get(k,'')
            remaining_groups.append(r)
            continue
        material=normalize_material(o.get('confirmed_material'))
        style=str(o.get('confirmed_style','')).strip()
        ids=o['item_ids'].split('|')
        issues=[]
        if o.get('same_material_verified','').strip().upper()!='YES':issues.append('REQUIRES_EXPLICIT_SAME_MATERIAL_YES')
        if not material:issues.append('INVALID_MATERIAL')
        if not style or len(style)>180:issues.append('CONFIRMED_STYLE_REQUIRED')
        if len(ids)!=len(set(ids)) or len(ids)!=int(o['variant_count']):issues.append('INVALID_VARIANT_MEMBERSHIP')
        for item in ids:
            if item not in pbyid or canonical(pbyid[item])!=o['shopify_product_id']:
                issues.append('PENDING_ITEM_CHANGED');break
            s=pbyid[item].get('resolved_style','').strip()
            if s and re.sub(r'\s+',' ',s).casefold()!=re.sub(r'\s+',' ',style).casefold():
                issues.append('CONFIRMED_STYLE_CONFLICT');break
            key='ITEM:'+item
            prior=existingrules.get(key)
            if prior and (prior.get('confirmed_material','').casefold()!=material.casefold()
                          or prior.get('confirmed_style','').casefold()!=style.casefold()):
                issues.append('ITEM_RULE_CONFLICT');break
        if issues:
            row=dict(o);row['status']='REVIEW_BLOCKED';row['validation_message']=';'.join(sorted(set(issues)))
            remaining_groups.append(row);stats['blocked_groups']+=1;continue
        stamp=datetime.datetime.now(datetime.timezone.utc).isoformat()
        for item in ids:
            p=pbyid[item];key='ITEM:'+item
            if key not in existingrules:
                rule={'rule_key':key,'scope':'ITEM','item_id':item,'style_key':'',
                      'confirmed_style':style,'confirmed_material':material,
                      'source':'GOOGLE_SHEETS_MATERIAL_PRODUCT_REVIEW','approved_at':stamp}
                existingrules[key]=rule;updated_rules.append(rule);stats['new_item_rules']+=1
            if not any(h.get('rule_key')==key and h.get('item_id')==item for h in updated_hist):
                updated_hist.append({**p,'confirmed_style':style,'confirmed_material':material,
                    'status':'APPROVE','staff_note':o.get('staff_note',''),'rule_key':key,'processed_at':stamp})
        done.update(ids);stats['approved_groups']+=1
    present={g['group_id'] for g in existing}
    remaining_groups.extend(g for g in desired if g['group_id'] not in present)
    return remaining_groups,updated_rules,updated_hist,done,stats


def append_rows(sheet,tab,rows,fields):
    if rows:
        sheet.call('POST','/values/'+tab+'!A1:append?valueInputOption=RAW&insertDataOption=INSERT_ROWS',
                   json={'values':[[str(r.get(k,'')) for k in fields] for r in rows]})

def ensure_tab(sheet):
    titles={x['properties']['title'] for x in sheet.call('GET','?fields=sheets.properties.title').get('sheets',[])}
    if TAB not in titles:
        sheet.call('POST',':batchUpdate',json={'requests':[{'addSheet':{'properties':{'title':TAB}}}]})
        sheet.call('PUT','/values/'+TAB+'!A1?valueInputOption=RAW',json={'values':[FIELDS]})

def reconcile_tab(sheet,snapshot,desired):
    latest=sheet.get_tab(TAB,FIELDS)
    if latest!=snapshot:raise RuntimeError('CONCURRENT_SHEET_CHANGE: '+TAB)
    ids=[x['group_id'] for x in snapshot];wanted={x['group_id'] for x in desired}
    if len(set(ids))!=len(ids):raise ValueError('DUPLICATE_MATERIAL_REVIEW_KEYS')
    additions=[x for x in desired if x['group_id'] not in ids]
    removal_indices=[i+1 for i,x in enumerate(snapshot) if x['group_id'] not in wanted]
    # Update only status/error message for blocked rows; keep staff input intact.
    for i,old in enumerate(snapshot, start=2):
        updated=next((x for x in desired if x['group_id']==old['group_id']),None)
        if updated and (updated.get('status','')!=old.get('status','') or
                        updated.get('validation_message','')!=old.get('validation_message','')):
            sheet.call('PUT',f'/values/{TAB}!K{i}:L{i}?valueInputOption=RAW',
                       json={'values':[[updated.get('status',''),updated.get('validation_message','')]]})
    append_rows(sheet,TAB,additions,FIELDS)
    if removal_indices:
        current=sheet.get_tab(TAB,FIELDS)
        # Own status/error updates are allowed; identity and staff-entered inputs must not change.
        for a,b in zip(current[:len(snapshot)],snapshot):
            if any(a.get(k)!=b.get(k) for k in FIELDS if k not in ('status','validation_message')):
                raise RuntimeError('CONCURRENT_SHEET_CHANGE_AFTER_APPEND: '+TAB)
        sid=next(x['properties']['sheetId'] for x in sheet.call('GET','?fields=sheets.properties(sheetId,title)')['sheets'] if x['properties']['title']==TAB)
        sheet.call('POST',':batchUpdate',json={'requests':[
            {'deleteDimension':{'range':{'sheetId':sid,'dimension':'ROWS','startIndex':i,'endIndex':i+1}}}
            for i in sorted(removal_indices,reverse=True)]})

def sync(out,local=False,spreadsheet_id=None):
    out=Path(out);audit=load_csv(out/'audit.csv')
    sheet=None
    if local:
        pending=load_csv(out/'Pending_Material.csv') if (out/'Pending_Material.csv').exists() else []
        approved=load_csv(out/'Approved_Rules.csv') if (out/'Approved_Rules.csv').exists() else []
        history=load_csv(out/'History.csv') if (out/'History.csv').exists() else []
        review=load_csv(out/(TAB+'.csv')) if (out/(TAB+'.csv')).exists() else []
    else:
        import os
        sheet=GoogleSheets(spreadsheet_id or os.environ['MATERIAL_SHEET_ID']);sheet.verify_tabs();ensure_tab(sheet)
        pending=sheet.get_tab('Pending_Material',PENDING_FIELDS)
        approved=sheet.get_tab('Approved_Rules',RULE_FIELDS)
        history=sheet.get_tab('History',HISTORY_FIELDS)
        review=sheet.get_tab(TAB,FIELDS)
    desired=material_candidates(pending,audit)
    new_queue,rules,hist,done,stats=process_reviews(review,desired,pending,approved,history)
    if local:
        export_csv(out/'Approved_Rules.csv',rules,RULE_FIELDS);export_csv(out/'History.csv',hist,HISTORY_FIELDS)
    else:
        if (sheet.get_tab(TAB,FIELDS)!=review or
            sheet.get_tab('Approved_Rules',RULE_FIELDS)!=approved or
            sheet.get_tab('History',HISTORY_FIELDS)!=history or
            sheet.get_tab('Pending_Material',PENDING_FIELDS)!=pending):
            raise RuntimeError('CONCURRENT_MATERIAL_EDIT: re-run safely')
        append_rows(sheet,'Approved_Rules',rules[len(approved):],RULE_FIELDS)
        append_rows(sheet,'History',hist[len(history):],HISTORY_FIELDS)
    export_csv(out/'sheet_approved_rules.csv',rules,RULE_FIELDS)
    if done:
        from unified_rules import rebuild
        rebuild(out)
        updated_pending=build_pending(out/'audit.csv',[p for p in pending if p['item_id'] not in done],rules)
        if local:export_csv(out/'Pending_Material.csv',updated_pending,PENDING_FIELDS)
        else:reconcile_material_pending(sheet,pending,updated_pending)
    if local:export_csv(out/(TAB+'.csv'),new_queue,FIELDS)
    else:reconcile_tab(sheet,review,new_queue)
    report={'pending_material_before':len(pending),'candidate_groups':len(desired),
        'candidate_variant_rows':sum(int(g['variant_count']) for g in desired),
        'pending_group_review_after':len(new_queue),**stats,'gmc_write':False}
    (out/'material_product_group_summary.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
    return report

if __name__=='__main__':
    ap=argparse.ArgumentParser();ap.add_argument('--out',default='out');ap.add_argument('--local',action='store_true');ap.add_argument('--sheet-id')
    a=ap.parse_args();print(json.dumps(sync(a.out,a.local,a.sheet_id),indent=2))

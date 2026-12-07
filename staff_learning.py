"""Conservative learning from persistent, employee-approved rules.

No GMC write, no inferred cross-product approvals. Cross-product signals become
suggestions ONLY, inside the existing three Pending tabs.
"""
from __future__ import annotations
from collections import defaultdict,Counter
import csv, json, re, unicodedata
from pathlib import Path

BLOCKED={'','unknown','n/a','na','tbd','?'}

def valid_staff_value(value, maximum=180):
    """Validate safe content/transport, not employees' domain terminology."""
    s=str(value or '').strip()
    if not s or len(s)>maximum or s.casefold() in BLOCKED:return False
    if s[0] in '=+@':return False
    if s[0]=='-' and (len(s)==1 or s[1].isdigit() or s[1] in '=+@'):return False
    if any(unicodedata.category(c) in ('Cc','Cs','Cf') for c in s):return False
    return True

def fingerprint(value):
    return ' '.join(unicodedata.normalize('NFKC',str(value or '')).casefold().split())

def build(rows,attr_rules=(),material_rules=(),min_support=2):
    """Only exact, conflict-free title+variant fingerprints with >=2 independent products.

    Material is never inferred across product IDs. Pattern NBT914 is exempt.
    """
    rows_by_id={r.get('id'):r for r in rows}
    by_product=defaultdict(list)
    for row in rows:by_product[str(row.get('shopify_product_id',''))].append(row)
    votes=defaultdict(lambda:defaultdict(set)); collisions=defaultdict(set)
    for rule in attr_rules:
        attr=rule.get('attribute','').upper()
        if attr not in ('COLOR','PATTERN'):continue
        val=str(rule.get('confirmed_value','')).strip()
        if not valid_staff_value(val) or val=='NOT_APPLICABLE':continue
        if attr=='COLOR':
            candidates=[rows_by_id.get(rule.get('item_id'))]
        else:
            candidates=by_product.get(str(rule.get('product_id','')),[])
        for row in candidates:
            if not row or row.get('shopify_status')!='SHOPIFY_VERIFIED':continue
            title=fingerprint(row.get('title'))
            # Color still varies by variant: exact variant options and style required.
            options=fingerprint(row.get('variant_options')) if attr=='COLOR' else ''
            key=(attr,title,options)
            if not title:continue
            if attr=='PATTERN' and re.search(r'\bNBT914\b',row.get('title',''),re.I):continue
            pid=str(row.get('shopify_product_id',''))
            if not pid:continue
            votes[key][fingerprint(val)].add(pid)
            collisions[(key,fingerprint(val))].add(val)
    learned={};blocked=0
    for key,values in votes.items():
        if len(values)!=1:
            blocked+=1;continue
        normalized,ids=next(iter(values.items()))
        if len(ids)>=min_support:
            learned[key]={'value':sorted(collisions[(key,normalized)])[0], 'independent_products':len(ids),'attribute':key[0]}
    return learned,{'learned_exact_signatures':len(learned),'conflicting_signatures':blocked,'min_independent_product_support':min_support,'auto_approved_from_learning':0,'gmc_write':False}

def hint(row,attribute,learned):
    attr=attribute.upper()
    if attr not in ('COLOR','PATTERN'):return None
    if attr=='PATTERN' and re.search(r'\bNBT914\b',row.get('title',''),re.I):return None
    key=(attr,fingerprint(row.get('title')),fingerprint(row.get('variant_options')) if attr=='COLOR' else '')
    return learned.get(key)

def material_style_hints(rows,material_rules=(),min_support=2):
    """Learn subtype *suggestions* from independent approved PRODUCT/ITEM rules.

    A raw generic style like Women can map to multiple subtypes; conflicts
    disable learned hints rather than letting the majority overwrite staff.
    """
    by_id={r.get('id'):r for r in rows}
    known=defaultdict(lambda:defaultdict(set))
    for rule in material_rules:
        if rule.get('scope') not in ('ITEM','PRODUCT'):continue
        row=by_id.get(rule.get('item_id'))
        if not row:continue
        raw=fingerprint(row.get('variant_style'))
        target=str(rule.get('confirmed_style','')).strip()
        pid=str(row.get('shopify_product_id',''))
        if not raw or not target or not pid:continue
        known[raw][fingerprint(target)].add(pid)
    hints={};conflicts=0
    for raw,mapping in known.items():
        if len(mapping)!=1:
            conflicts+=1;continue
        normalized,ids=next(iter(mapping.items()))
        if len(ids)<min_support:continue
        # Recover original verified staff spelling, not an invented alias.
        for rule in material_rules:
            target=str(rule.get('confirmed_style','')).strip()
            if fingerprint(target)==normalized:
                hints[raw]=target;break
    return hints,conflicts

def report(out,rows,attr_rules,material_rules=()):
    learned,stats=build(rows,attr_rules,material_rules)
    material_hints,material_conflicts=material_style_hints(rows,material_rules)
    stats['material_style_suggestions']=len(material_hints)
    stats['conflicting_material_style_signals']=material_conflicts
    out=Path(out);out.mkdir(parents=True,exist_ok=True)
    (out/'staff_learning_summary.json').write_text(json.dumps({**stats,'attribute_rules_seen':len(attr_rules),'material_rules_seen':len(material_rules)},ensure_ascii=False,indent=2),encoding='utf-8')
    return learned

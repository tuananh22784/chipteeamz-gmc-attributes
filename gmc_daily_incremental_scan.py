"""Bounded GMC processed-product incremental scan into the existing audit cache.

Read-only for GMC and Shopify. New products are appended to audit.csv; existing
approvals and staff decisions are never overwritten. Scan progression is stored
separately from the historic V1.3 audit-live checkpoint.
"""
import argparse
import csv
import json
import os
import tempfile
from pathlib import Path

from engine import COLUMNS, Reporter, atomic_json, is_missing_color
from live import merchant_page, shopify_descriptions
from unified_rules import rulebook, augment, description_evidence, shirt_jersey_evidence

STATE = 'gmc_daily_scan_checkpoint.json'


def identities(path):
    with path.open(encoding='utf-8-sig', newline='') as f:
        reader = csv.DictReader(f)
        if reader.fieldnames != COLUMNS:
            raise ValueError('AUDIT_SCHEMA_CHANGED: cannot merge GMC incremental scan')
        seen = set()
        for row in reader:
            key = (row['id'], row['language'], row['feed_label'])
            if key in seen:
                raise ValueError('DUPLICATE_AUDIT_ID: refusing daily scan merge')
            seen.add(key)
    return seen


def append_new_audit(path, rows):
    """Flush each page before committing its token. Duplicate replay is safe."""
    if not rows:
        return
    with path.open('a', encoding='utf-8', newline='') as f:
        writer = csv.DictWriter(f, fieldnames=COLUMNS, extrasaction='ignore')
        writer.writerows(rows)
        f.flush()
        os.fsync(f.fileno())


def run(out, account, page_size=500, max_pages=3):
    out = Path(out)
    audit = out/'audit.csv'
    if not audit.is_file():
        raise ValueError('MISSING_AUDIT_CACHE: refusing to replace historic audit')
    if not (1 <= page_size <= 1000 and 1 <= max_pages <= 20):
        raise ValueError('page_size 1..1000, max_pages 1..20 required')
    known = identities(audit)
    material_rules = rulebook()
    # The existing read-only material mapping must be applied to NEW audit rows
    # before Pending_Material is generated. Raw engine.Reporter rows do not
    # populate material_decision, so skipping this would silently omit them.
    approved = {}
    approved_file = out/'sheet_approved_rules.csv'
    if approved_file.exists():
        with approved_file.open(encoding='utf-8-sig', newline='') as f:
            for rule in csv.DictReader(f):
                key = rule.get('rule_key','')
                if key and rule.get('confirmed_material'):
                    if key in approved and approved[key]['confirmed_material'] != rule['confirmed_material']:
                        raise ValueError('CONFLICTING_MATERIAL_APPROVALS: cannot scan safely')
                    approved[key] = rule
    augment.staff_rules = approved
    material_desc_evidence = description_evidence(out)
    material_shirt_evidence = shirt_jersey_evidence(out)
    legacy_cp_path = out/'checkpoint.json'
    if not legacy_cp_path.exists():
        raise ValueError('MISSING_LEGACY_CHECKPOINT: daily scan cannot proceed safely')
    legacy_cp = json.loads(legacy_cp_path.read_text(encoding='utf-8'))
    if legacy_cp.get('account') != str(account) or legacy_cp.get('schema') != 3:
        raise ValueError('LEGACY_CHECKPOINT_ACCOUNT_OR_SCHEMA_MISMATCH')
    # The audit is authoritative; a previous interrupted run may have appended
    # rows before updating the legacy count. Reconcile only this derived count.
    if int(legacy_cp.get('scanned',-1)) > len(known):
        raise ValueError('LEGACY_CHECKPOINT_AHEAD_OF_AUDIT')
    if int(legacy_cp.get('scanned',-1)) < len(known):
        legacy_cp['scanned'] = len(known)
        atomic_json(legacy_cp_path, legacy_cp)
    cp_path = out/STATE
    state = json.loads(cp_path.read_text(encoding='utf-8')) if cp_path.exists() else {}
    if state and (state.get('account') != str(account) or state.get('page_size') != page_size or state.get('schema') != 1):
        raise ValueError('DAILY_SCAN_CHECKPOINT_MISMATCH: no implicit reset')
    cursor = state.get('next_page_token', '')
    cycle = state.get('cycle', 1)
    totals = {'pages':0, 'products_seen':0, 'new_audit_products':0,
              'new_missing_color':0, 'new_missing_pattern':0,
              'new_missing_material':0, 'existing_untouched':0,
              'complete_products_skipped':0}
    for _ in range(max_pages):
        # All API calls precede CSV/checkpoint mutation for this page.
        items, next_cursor = merchant_page(cursor, page_size)
        if next_cursor and next_cursor == cursor:
            raise ValueError('NONADVANCING_MERCHANT_CURSOR')
        # Save Shopify calls for products already present in the audit.
        fresh = []
        page_keys = set()
        for item in items:
            key = (str(item.get('offerId') or item.get('id') or ''),
                   str(item.get('contentLanguage') or item.get('language') or 'en'),
                   str(item.get('feedLabel') or 'US'))
            if key in known or key in page_keys:
                totals['existing_untouched'] += 1
                continue
            if not key[0] or key[1] != 'en' or key[2] != 'US':
                continue
            attrs = item.get('productAttributes') or {}
            # Only missing-attribute items enter the staff review audit. A fully
            # populated item can be reconsidered in the next full scan cycle.
            if (not is_missing_color(attrs.get('color')) and
                str(attrs.get('pattern') or '').strip() and
                str(attrs.get('material') or '').strip()):
                totals['complete_products_skipped'] += 1
                continue
            fresh.append(item)
            page_keys.add(key)
        if fresh:
            shopify_descriptions(fresh)
        with tempfile.TemporaryDirectory(prefix='daily_gmc_page_', dir=out) as td:
            reporter = Reporter(td)
            try:
                for item in fresh:
                    reporter.process(item)
                reporter.sync()
            finally:
                reporter.close()
            with (Path(td)/'audit.csv').open(encoding='utf-8-sig', newline='') as f:
                rows = [augment(row, material_rules, material_desc_evidence,
                                material_shirt_evidence) for row in csv.DictReader(f)]
        # Only truly missing attributes need queue consideration; preserving
        # complete rows is useful for material PRODUCT/STYLE sibling decisions.
        append_new_audit(audit, rows)
        known.update((r['id'], r['language'], r['feed_label']) for r in rows)
        legacy_cp['scanned'] = len(known)
        atomic_json(legacy_cp_path, legacy_cp)
        totals['new_audit_products'] += len(rows)
        totals['new_missing_color'] += sum(is_missing_color(r['current_color']) for r in rows)
        totals['new_missing_pattern'] += sum(not r['current_pattern'].strip() for r in rows)
        totals['new_missing_material'] += sum(not r['current_material'].strip() for r in rows)
        totals['products_seen'] += len(items)
        totals['pages'] += 1
        if not next_cursor:
            # One full walk is complete. The next scheduled run starts a fresh
            # walk; no product is removed from the audit by this reset.
            cycle += 1
        state = {'schema':1,'account':str(account),'page_size':page_size,
                 'next_page_token':next_cursor,'cycle':cycle,
                 'total_pages_scanned':state.get('total_pages_scanned',0)+1,
                 'total_new_products':state.get('total_new_products',0)+len(rows)}
        atomic_json(cp_path,state)
        cursor = next_cursor
        if not cursor:
            break
    totals.update({'account':str(account),'cycle':cycle,'has_next_page':bool(cursor),
                   'next_page_token_stored':bool(cursor),'gmc_write':False,
                   'shopify_write':False,'pending_generation':'downstream_material_and_attribute_sync'})
    atomic_json(out/'gmc_daily_scan_summary.json',totals)
    return totals


def main():
    p=argparse.ArgumentParser()
    p.add_argument('--out',default='out')
    p.add_argument('--account',default=os.getenv('GMC_ACCOUNT_ID','535067632'))
    p.add_argument('--page-size',type=int,default=500)
    p.add_argument('--max-pages',type=int,default=3)
    args=p.parse_args()
    print(json.dumps(run(args.out,args.account,args.page_size,args.max_pages),indent=2))

if __name__=='__main__':
    main()

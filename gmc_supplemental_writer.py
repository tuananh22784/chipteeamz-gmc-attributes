"""Safe Merchant API supplemental write for staff-approved GMC attributes.

No write occurs unless --write and explicit account/data-source confirmation are provided.
Never edits the Simprosys primary data source or assumes supplemental feed rules are linked.
"""
from __future__ import annotations
import argparse
import base64
import csv
import json
import os
import re
import time
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import quote

ACCOUNT_DEFAULT = '535067632'
API = 'https://merchantapi.googleapis.com'
FIELDS = {'COLOR': 'color', 'PATTERN': 'pattern', 'MATERIAL': 'material'}
ID_RE = re.compile(r'^shopify_US_(\d+)_(\d+)$')


def rows_csv(path):
    with open(path, newline='', encoding='utf-8-sig') as f:
        return list(csv.DictReader(f))


def product_key(row):
    offer = str(row['id']).strip()
    match = ID_RE.fullmatch(offer)
    if not match or str(row.get('shopify_product_id', '')) != match.group(1) or str(row.get('shopify_variant_id', '')) != match.group(2):
        raise ValueError('Invalid Shopify item identity: ' + offer)
    language = str(row.get('language', '')).strip()
    label = str(row.get('feed_label', '')).strip()
    if language != 'en' or label != 'US':
        raise ValueError('Unexpected language or feed label: ' + offer)
    return ('en', 'US', offer)


def rule_matches(row, rule, attr):
    if rule.get('attribute', '').upper() != attr or rule.get('source') not in ('GOOGLE_SHEETS_STAFF', 'GOOGLE_SHEETS_STAFF_GROUP'):
        return False
    scope = rule.get('scope', '').upper()
    if attr == 'COLOR':
        return scope == 'ITEM' and rule.get('item_id') == row['id']
    if attr == 'PATTERN':
        return (scope == 'PRODUCT' and rule.get('product_id') == row['shopify_product_id']) or (scope == 'ITEM' and rule.get('item_id') == row['id'])
    return False


def build_staff_plan(audit, attributes, materials):
    rules = defaultdict(list)
    for r in attributes:
        rules[r.get('attribute', '').upper()].append(r)
    mat_by_key = defaultdict(list)
    for r in materials:
        mat_by_key[r.get('rule_key', '')].append(r)
    plan, conflicts = [], []
    seen = set()
    for row in audit:
        # Historical/non-Shopify records can remain in audit. Only export identity-verified Shopify offers.
        if not ID_RE.fullmatch(str(row.get('id', ''))):
            continue
        lang, label, offer = product_key(row)
        if offer in seen:
            raise ValueError('Duplicate audit item ' + offer)
        seen.add(offer)
        fields = {}
        provenance = {}
        for attr in ('COLOR', 'PATTERN'):
            value = str(row.get('approved_' + attr.lower(), '')).strip()
            if not value or value == 'NOT_APPLICABLE':
                continue
            matches = [r for r in rules[attr] if rule_matches(row, r, attr)]
            if not matches:
                continue
            values = {str(r.get('confirmed_value', '')).strip() for r in matches}
            if len(values) != 1 or value not in values:
                conflicts.append({'id': offer, 'attribute': attr, 'reason': 'rule vs audit mismatch'})
                continue
            fields[FIELDS[attr]] = value
            provenance[attr] = [r['rule_key'] for r in matches]
        material = str(row.get('approved_material', '')).strip()
        if material and row.get('material_decision') == 'STAFF_APPROVED_READ_ONLY':
            key = str(row.get('material_rule_id', '')).strip()
            # material_rule_id could refer to fabric master; search by rule identity instead
            applicable = []
            for r in materials:
                if r.get('source') != 'GOOGLE_SHEETS_STAFF' or str(r.get('confirmed_material', '')).strip() != material:
                    continue
                scope = r.get('scope', '').upper()
                if scope == 'ITEM' and r.get('item_id') == offer:
                    applicable.append(r)
                elif scope == 'PRODUCT' and r.get('rule_key') == 'PRODUCT:' + row['shopify_product_id']:
                    applicable.append(r)
                elif scope == 'STYLE' and str(r.get('style_key', '')).strip() and r.get('rule_key', '').startswith('STYLE:'):
                    # STYLE rules are not exported without an independent exact-style check.
                    pass
            if applicable:
                fields['material'] = material
                provenance['MATERIAL'] = [r['rule_key'] for r in applicable]
            else:
                conflicts.append({'id': offer, 'attribute': 'MATERIAL', 'reason': 'no matching approved material ITEM/PRODUCT rule'})
        if fields:
            plan.append({'id': offer, 'offerId': offer, 'contentLanguage': lang, 'feedLabel': label,
                         'productAttributes': fields, 'rule_keys': provenance})
    if conflicts:
        # Don't drop a conflicting attribute silently: fail closed.
        raise ValueError(f'{len(conflicts)} staff rule conflicts, first: {conflicts[0]}')
    return sorted(plan, key=lambda x: x['id'])


def apply_frozen_lock(plan, lock_path):
    """Select exact frozen offers AND require identical attributes and rule provenance."""
    lock = json.loads(Path(lock_path).read_text(encoding='utf-8'))
    if lock.get('account') != ACCOUNT_DEFAULT:
        raise ValueError('Frozen lock account mismatch')
    entries = lock.get('items', [])
    if not entries or len(entries) > 100:
        raise ValueError('Frozen lock must contain 1-100 items')
    by_id = {p['id']: p for p in plan}
    if len(by_id) != len(plan):
        raise ValueError('Duplicate offer in regenerated plan')
    picked, seen = [], set()
    for item in entries:
        offer = item.get('id', '')
        if offer in seen:
            raise ValueError('Duplicate item in frozen lock')
        seen.add(offer)
        expected = by_id.get(offer)
        if not expected:
            raise ValueError('Locked offer is no longer eligible: ' + offer)
        if expected != item:
            raise ValueError('Locked offer has changed attributes or rule provenance: ' + offer)
        picked.append(expected)
    return picked


def resource_id(p):
    raw = '~'.join((p['contentLanguage'], p['feedLabel'], p['offerId']))
    return base64.urlsafe_b64encode(raw.encode()).decode().rstrip('=')


class MerchantClient:
    def __init__(self, session):
        self.session = session

    @classmethod
    def authorized(cls):
        import google.auth
        from google.auth.transport.requests import AuthorizedSession
        creds, _ = google.auth.default(scopes=['https://www.googleapis.com/auth/content'])
        return cls(AuthorizedSession(creds))

    def request(self, method, path, **kw):
        response = self.session.request(method, API + path, timeout=25, **kw)
        try:
            result = response.json()
        except Exception:
            result = {'message': response.text[:500]}
        return response.status_code, result

    def source(self, source):
        return self.request('GET', '/datasources/v1/' + source)

    def product(self, account, product):
        return self.request('GET', f'/products/v1/accounts/{account}/products/{resource_id(product)}')

    def patch(self, account, source, product):
        fields = product['productAttributes']
        body = {'name': f'accounts/{account}/productInputs/{resource_id(product)}',
                'offerId': product['offerId'], 'contentLanguage': product['contentLanguage'],
                'feedLabel': product['feedLabel'], 'productAttributes': fields}
        mask = ','.join('productAttributes.' + k for k in sorted(fields))
        return self.request('PATCH', f'/products/v1/accounts/{account}/productInputs/{resource_id(product)}',
                            params={'dataSource': source, 'updateMask': mask}, json=body)

    def insert(self, account, source, product):
        body = {k: product[k] for k in ('offerId', 'contentLanguage', 'feedLabel', 'productAttributes')}
        return self.request('POST', f'/products/v1/accounts/{account}/productInputs:insert',
                            params={'dataSource': source}, json=body)


def write_pilot(client, plan, account, source, limit, verify=False):
    code, config = client.source(source)
    if code != 200 or config.get('input') != 'API' or 'supplementalProductDataSource' not in config:
        raise RuntimeError('Data source must be an existing API SUPPLEMENTAL product data source')
    results = []
    for product in plan[:limit]:
        item = {'id': product['id'], 'attributes': product['productAttributes'], 'status': None}
        status, old = client.product(account, product)
        if status != 200 or old.get('offerId') != product['offerId']:
            item.update(status='BLOCKED_PRIMARY_PRODUCT_MISSING', http_status=status)
            results.append(item)
            continue
        status, reply = client.patch(account, source, product)
        if status == 404:
            status, reply = client.insert(account, source, product)
        if status not in (200, 201):
            item.update(status='WRITE_FAILED', http_status=status, error=str(reply.get('error', reply))[:450])
            results.append(item)
            continue
        item.update(status='INPUT_ACCEPTED', http_status=status)
        if verify:
            vstatus, processed = client.product(account, product)
            actual = processed.get('productAttributes', {}) if vstatus == 200 else {}
            item['status'] = 'PROCESSED_MATCH' if all(actual.get(k) == v for k, v in product['productAttributes'].items()) else 'PENDING_PROCESSING_OR_RULE_CONFIG'
            item['processed_http_status'] = vstatus
        results.append(item)
    return results


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--out', default='out')
    ap.add_argument('--write', action='store_true')
    ap.add_argument('--account', default=ACCOUNT_DEFAULT)
    ap.add_argument('--source', default=os.getenv('GMC_SUPPLEMENTAL_DATASOURCE', ''))
    ap.add_argument('--confirm-account', default='')
    ap.add_argument('--ack-linked', action='store_true')
    ap.add_argument('--limit', type=int, default=10)
    ap.add_argument('--verify', action='store_true')
    ap.add_argument('--verify-only', action='store_true')
    ap.add_argument('--attribute', choices=['all','color','pattern','material'], default='all')
    ap.add_argument('--lock-file', default='')
    args = ap.parse_args()
    if not 1 <= args.limit <= 100:
        ap.error('--limit must be from 1 to 100')
    out = Path(args.out)
    plan = build_staff_plan(rows_csv(out/'audit.csv'), rows_csv(out/'sheet_approved_attribute_rules.csv'), rows_csv(out/'sheet_approved_rules.csv'))
    if args.attribute != 'all':
        plan = [p for p in plan if args.attribute in p['productAttributes']]
    if args.write or args.verify_only:
        if not args.lock_file:
            ap.error('--lock-file is mandatory for write_pilot and verify_only')
    if args.lock_file:
        if args.attribute != 'all':
            ap.error('Frozen pilot must use --attribute all to prevent partial changes')
        plan = apply_frozen_lock(plan, args.lock_file)
        if args.limit != len(plan):
            ap.error('--limit must equal the frozen pilot item count')
    (out/'gmc_write_plan.json').write_text(json.dumps({'count': len(plan), 'preview': plan[:args.limit], 'locked':bool(args.lock_file)}, indent=2, ensure_ascii=False))
    if args.write and args.verify_only:
        ap.error('--write and --verify-only cannot be combined')
    if args.write or args.verify_only:
        if args.confirm_account != args.account or not args.ack_linked:
            ap.error('Explicit account confirmation and linked supplemental source acknowledgement required')
        if not re.fullmatch(r'accounts/' + re.escape(args.account) + r'/dataSources/\d+', args.source):
            ap.error('GMC_SUPPLEMENTAL_DATASOURCE must specify an actual source for the same merchant account')
        client = MerchantClient.authorized()
        if args.verify_only:
            results = []
            for p in plan[:args.limit]:
                status, processed = client.product(args.account, p)
                attrs = processed.get('productAttributes', {}) if status == 200 else {}
                matched = {k: attrs.get(k) == v for k, v in p['productAttributes'].items()}
                results.append({'id':p['id'], 'status':'PROCESSED_MATCH' if status == 200 and all(matched.values()) else 'MISMATCH_OR_PROCESSING', 'expected':p['productAttributes'], 'observed':{k:attrs.get(k) for k in matched}, 'matched':matched})
            result = {'mode':'VERIFY_ONLY', 'account':args.account, 'source':args.source, 'selected':len(results), 'results':results}
        else:
            results = write_pilot(client, plan, args.account, args.source, args.limit, args.verify)
            result = {'mode': 'WRITE_PILOT', 'account': args.account, 'source': args.source, 'selected': len(results), 'results': results}
    else:
        result = {'mode': 'DRY_RUN', 'account': args.account, 'selected': min(len(plan), args.limit), 'total_eligible': len(plan), 'gmc_write': False}
    (out/'gmc_write_report.json').write_text(json.dumps(result, indent=2, ensure_ascii=False))
    print(json.dumps({k:v for k,v in result.items() if k != 'results'}, indent=2))
    if args.write and any(r['status'] not in ('INPUT_ACCEPTED', 'PROCESSED_MATCH', 'PENDING_PROCESSING_OR_RULE_CONFIG') for r in results):
        raise SystemExit('Some writes failed or were blocked; inspect gmc_write_report.json')


if __name__ == '__main__':
    main()

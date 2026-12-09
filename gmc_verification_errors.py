"""Sync Merchant API verification exceptions into a separate employee Google Sheets tab.

Does not modify any existing review tab, Merchant Center product, or Shopify data.
Rows represent the latest known state of a product/attribute; staff_note is preserved.
"""
from __future__ import annotations
import argparse
import csv
import json
import os
from datetime import datetime, timezone
from pathlib import Path

TAB = 'GMC_Verification_Errors'
FIELDS = ['product_id', 'attribute', 'expected', 'observed', 'status', 'http_status',
          'error_detail', 'first_seen_utc', 'last_checked_utc', 'github_run_id', 'resolution', 'staff_note']
ATTRS = ('color', 'material', 'pattern')


def report_issues(report, timestamp=None, run_id=''):
    """One exception per attribute; no approved/matching records are errors."""
    now = timestamp or datetime.now(timezone.utc).isoformat(timespec='seconds')
    mode = report.get('mode')
    if mode not in ('VERIFY_ONLY', 'WRITE_PILOT'):
        raise ValueError('Refusing error sync for mode '+str(mode))
    issue_rows, successes = [], set()
    for result in report.get('results', []):
        pid = str(result.get('id', ''))
        if not pid.startswith('shopify_US_'):
            raise ValueError('Unexpected product ID in GMC report')
        expected = result.get('expected', result.get('attributes', {})) or {}
        observed = result.get('observed', {}) or {}
        matched = result.get('matched', {}) or {}
        for attr in expected:
            if attr not in ATTRS:
                continue
            if mode == 'VERIFY_ONLY':
                good = result.get('status') == 'PROCESSED_MATCH' and matched.get(attr) is True
                status = 'PROCESSED_MATCH' if good else ('ATTRIBUTE_NOT_OBSERVED' if observed.get(attr) in ('', None) else 'PROCESSED_MISMATCH')
                detail = '' if good else ('Google processed value missing or not yet available' if status == 'ATTRIBUTE_NOT_OBSERVED' else 'Processed value differs from approved value')
            else:
                good = result.get('status') in ('INPUT_ACCEPTED', 'PROCESSED_MATCH')
                status = 'INPUT_ACCEPTED' if good else str(result.get('status', 'WRITE_FAILED'))
                detail = str(result.get('error', ''))
            key = (pid, attr)
            if good:
                successes.add(key)
                continue
            issue_rows.append({'product_id':pid,'attribute':attr, 'expected':str(expected[attr]),
                'observed':str(observed.get(attr, '') if observed.get(attr) is not None else ''),
                'status':status,'http_status':str(result.get('http_status',result.get('processed_http_status',''))),
                'error_detail':detail[:500], 'first_seen_utc':now, 'last_checked_utc':now,
                'github_run_id':run_id, 'resolution':'OPEN', 'staff_note':''})
    return issue_rows, successes


def reconcile(existing, issues, successes):
    """Update errors without destroying manually entered notes or historical resolution."""
    by_key = {}
    ordered = []
    for row in existing:
        key = (row['product_id'], row['attribute'])
        if key in by_key:
            raise ValueError('Duplicate verification key in tab; refusing to overwrite')
        by_key[key] = dict(row)
        ordered.append(key)
    for issue in issues:
        key = (issue['product_id'], issue['attribute'])
        old = by_key.get(key)
        if old:
            issue = {**issue, 'first_seen_utc':old.get('first_seen_utc') or issue['first_seen_utc'],
                     'staff_note':old.get('staff_note', '')}
        else:
            ordered.append(key)
        by_key[key] = issue
    # Mark resolved only for attributes explicitly verified as matching. Never infer from absence.
    for key in successes:
        row = by_key.get(key)
        if row and row.get('resolution') != 'RESOLVED':
            row['resolution'] = 'RESOLVED'
            row['status'] = 'PROCESSED_MATCH' if row.get('status') != 'INPUT_ACCEPTED' else row['status']
    return [by_key[key] for key in ordered]


def load_existing(sheet):
    data = sheet.call('GET', '/values/'+TAB+'!A1:L100000').get('values', [])
    if not data:
        return []
    if data[0] != FIELDS:
        raise ValueError('Verification tab headers were changed; refusing overwrite')
    return [dict(zip(FIELDS, row + ['']*(len(FIELDS)-len(row))))
            for row in data[1:] if any(str(v).strip() for v in row)]


def ensure_tab(sheet):
    metadata = sheet.call('GET', '?fields=sheets(properties(sheetId,title,index))')
    tabs = [s['properties'] for s in metadata.get('sheets', [])]
    match = [t for t in tabs if t['title'] == TAB]
    if match:
        return match[0]['sheetId']
    # User requested fifth tab after the existing four tabs. Preserve existing order.
    response = sheet.call('POST', ':batchUpdate', json={'requests':[{'addSheet':{'properties':{
        'title':TAB,'index':min(4, len(tabs)), 'gridProperties':{'frozenRowCount':1}}}}]})
    sid = response['replies'][0]['addSheet']['properties']['sheetId']
    # Only style the new tab; existing sheets are untouched.
    sheet.call('POST', ':batchUpdate', json={'requests':[
        {'repeatCell':{'range':{'sheetId':sid,'startRowIndex':0,'endRowIndex':1},
            'cell':{'userEnteredFormat':{'backgroundColor':{'red':0.12,'green':0.22,'blue':0.36},
                 'textFormat':{'bold':True,'foregroundColor':{'red':1,'green':1,'blue':1}}}},
            'fields':'userEnteredFormat'}},
        {'updateDimensionProperties':{'range':{'sheetId':sid,'dimension':'COLUMNS','startIndex':0,'endIndex':1},
            'properties':{'pixelSize':330},'fields':'pixelSize'}},
        {'setBasicFilter':{'filter':{'range':{'sheetId':sid,'startRowIndex':0,'startColumnIndex':0,'endColumnIndex':len(FIELDS)}}}}
    ]})
    return sid


def sync(sheet, issues, successes):
    ensure_tab(sheet)
    old = load_existing(sheet)
    updated = reconcile(old, issues, successes)
    # Write once per run. Only this dedicated tab may be replaced.
    values = [FIELDS] + [[str(row.get(f,'')) for f in FIELDS] for row in updated]
    sheet.call('POST','/values/'+TAB+'!A1:L100000:clear',json={})
    sheet.call('PUT','/values/'+TAB+'!A1?valueInputOption=RAW',json={'values':values})
    return updated


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--report', default='out/gmc_write_report.json')
    ap.add_argument('--out',default='out')
    ap.add_argument('--local-only',action='store_true')
    args = ap.parse_args()
    report = json.loads(Path(args.report).read_text(encoding='utf-8'))
    issues, successes = report_issues(report,run_id=os.getenv('GITHUB_RUN_ID',''))
    out=Path(args.out);out.mkdir(parents=True,exist_ok=True)
    with (out/'gmc_verification_errors.csv').open('w',encoding='utf-8-sig',newline='') as f:
        writer=csv.DictWriter(f,fieldnames=FIELDS);writer.writeheader();writer.writerows(issues)
    if args.local_only:
        summary={'mode':report['mode'],'new_or_active_errors':len(issues),'verified_matches':len(successes),'sheet_updated':False}
    else:
        from material_sheet_sync import GoogleSheets
        sheet_id=os.getenv('MATERIAL_SHEET_ID','')
        if not sheet_id:raise RuntimeError('MATERIAL_SHEET_ID secret missing')
        sheet=GoogleSheets(sheet_id)
        updated=sync(sheet,issues,successes)
        summary={'mode':report['mode'],'new_or_active_errors':len(issues),'verified_matches':len(successes),
                 'sheet_updated':True, 'tab':TAB, 'tab_rows':len(updated)}
    (out/'gmc_verification_sheet_summary.json').write_text(json.dumps(summary,indent=2),encoding='utf-8')
    print(json.dumps(summary))


if __name__=='__main__':main()

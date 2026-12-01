from pathlib import Path
p=Path('/mnt/data/gmc_product_id_patch/pattern_group_queue.py')
s=p.read_text()
s=s.replace('def group_records(pending):', '''MERCHANT_ITEM_ID = re.compile(r'^shopify_([A-Za-z]{2})_([0-9]+)_([0-9]+)$', re.I)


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


def group_records(pending):''')
s=s.replace('    byprod={}\n    for p in pending:\n        if p.get(\'attribute\',\'PATTERN\')!=\'PATTERN\':continue\n        pid=str(p.get(\'product_id\',\'\')).strip()', "    byprod={}\n    for p in normalized_pattern_pending(pending):\n        pid=p['product_id']")
s=s.replace("    covered={str(x.get('product_id')) for x in rules if x.get('attribute')=='PATTERN' and x.get('scope')=='PRODUCT' and x.get('product_id')}\n    wanted=group_records([p for p in pending if str(p.get('product_id')) not in covered])\n    bypid={p['product_id']:p for p in pending if p.get('product_id')}", "    covered={str(x.get('product_id')) for x in rules if x.get('attribute')=='PATTERN' and x.get('scope')=='PRODUCT' and x.get('product_id')}\n    normalized=normalized_pattern_pending(pending)\n    wanted=group_records([p for p in normalized if p['product_id'] not in covered])\n    bypid={p['product_id']:p for p in normalized}")
p.write_text(s)

q=Path('/mnt/data/gmc_product_id_patch/tests/test_pattern_group_queue.py')
s=q.read_text().replace('from pattern_group_queue import group_records,process_group_approvals','from pattern_group_queue import group_records,process_group_approvals,canonical_pattern_product_id')
pos=s.index('    def test_group_exact_code_matching_design(self):')
s=s[:pos]+'''    def test_real_merchant_ids_same_product_different_variants(self):
        product='10315597283426'
        a=p(product,'Custom American Flag Smoke Strike HNT621','shopify_US_'+product+'_50532863148130')
        b=p(product,'Custom American Flag Smoke Strike HNT621','shopify_US_'+product+'_50532863377506')
        g=group_records([a,b])
        self.assertEqual(len(g),1)
        self.assertEqual(g[0]['product_ids'],product)
        self.assertEqual(g[0]['product_count'],'1')

    def test_full_item_id_in_product_id_is_normalized(self):
        a=p('shopify_US_10315597283426_50532863148130','American Flag Smoke HNT621')
        self.assertEqual(canonical_pattern_product_id(a),'10315597283426')

    def test_merchant_product_mismatch_is_rejected(self):
        bad=p('999','American Flag Smoke HNT621','shopify_US_10315597283426_50532863148130')
        with self.assertRaisesRegex(ValueError,'MERCHANT_PRODUCT_ID_MISMATCH'):
            group_records([bad])

    def test_merchant_variant_mismatch_is_rejected(self):
        bad=p('10315597283426','American Flag Smoke HNT621','shopify_US_10315597283426_50532863148130')
        bad['variant_id']='50532863377506'
        with self.assertRaisesRegex(ValueError,'MERCHANT_VARIANT_ID_MISMATCH'):
            group_records([bad])

    def test_different_product_ids_are_not_variants(self):
        a=p('10315597283426','Flag Smoke HNT621','shopify_US_10315597283426_50532863148130')
        b=p('10315597283427','Flag Smoke HNT621','shopify_US_10315597283427_50532863377506')
        g=group_records([a,b])
        self.assertEqual(len(g),2)  # no 2 common title tokens; do not group by code alone

'''+s[pos:]
q.write_text(s)

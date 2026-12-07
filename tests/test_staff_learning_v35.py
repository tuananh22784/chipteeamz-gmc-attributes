import unittest
from staff_learning import valid_staff_value, build, hint, material_style_hints
from attribute_sheet_sync import validate
from material_sheet_sync import normalize_material

class StaffLearningV35(unittest.TestCase):
    def test_staff_terminology(self):
        for value in ('Black color','Holographic color','Xanh dương','Splatter / Flame','100% Polyester'):
            self.assertTrue(valid_staff_value(value))
        self.assertEqual(normalize_material('Polyester + Air Layer'),'Polyester + Air Layer')
        self.assertEqual(normalize_material('90% cotton + 50% polyester'),'')

    def test_formula_and_control_protection(self):
        for value in ('=IMPORTXML("http://example.com")','@SUM(1,2)','+cmd','hello\nworld',''):
            self.assertFalse(valid_staff_value(value))
        self.assertFalse(valid_staff_value('A'*181))

    def test_exact_title_requires_independent_confirmations(self):
        rows=[];rules=[]
        for i in range(3):
            item=f'shopify_US_{100+i}_{200+i}'
            rows.append({'id':item,'shopify_product_id':str(100+i),'shopify_status':'SHOPIFY_VERIFIED','title':'Blue Roses Bowling Polo', 'variant_options':'L / Blue'})
            if i<2: rules.append({'attribute':'PATTERN','product_id':str(100+i),'confirmed_value':'Roses'})
        learned,summary=build(rows,rules)
        self.assertEqual(hint(rows[2],'PATTERN',learned)['value'],'Roses')
        self.assertEqual(summary['auto_approved_from_learning'],0)

    def test_conflicting_titles_not_learned(self):
        rows=[];rules=[]
        for pid,value in [('10','Roses'),('11','Butterfly')]:
            rows.append({'shopify_product_id':pid,'shopify_status':'SHOPIFY_VERIFIED','title':'Same Title'})
            rules.append({'attribute':'PATTERN','product_id':pid,'confirmed_value':value})
        learned,summary=build(rows,rules)
        self.assertFalse(learned)
        self.assertEqual(summary['conflicting_signatures'],1)

    def test_color_variant_key_required(self):
        rows=[];rules=[]
        for pid,opt in [('10','Blue / M'),('11','Red / M')]:
            item=f'shopify_US_{pid}_{pid}1'
            rows.append({'id':item,'shopify_product_id':pid,'shopify_status':'SHOPIFY_VERIFIED','title':'Flower Polo','variant_options':opt})
            rules.append({'attribute':'COLOR','item_id':item,'confirmed_value':'Blue'})
        learned,_=build(rows,rules)
        self.assertEqual(learned,{})

    def test_NBT914_excluded(self):
        rows=[{'shopify_product_id':str(i),'shopify_status':'SHOPIFY_VERIFIED','title':'NBT914 Leopard Polo'} for i in (10,11)]
        rules=[{'attribute':'PATTERN','product_id':str(i),'confirmed_value':'Leopard Print'} for i in (10,11)]
        learned,_=build(rows,rules)
        self.assertFalse(learned)

    def test_material_style_conflict_blocks(self):
        rows=[{'id':f'i{i}','variant_style':'Women','shopify_product_id':str(i)} for i in range(3)]
        rules=[{'scope':'PRODUCT','item_id':'i0','confirmed_style':'Short Sleeve Polo'},
               {'scope':'PRODUCT','item_id':'i1','confirmed_style':'Short Sleeve Polo'},
               {'scope':'PRODUCT','item_id':'i2','confirmed_style':'Quarter Zip'}]
        hint,conflict=material_style_hints(rows,rules)
        self.assertEqual(hint,{})
        self.assertEqual(conflict,1)

    def test_staff_pattern_text_not_semantically_rejected(self):
        row={'attribute':'PATTERN','scope':'PRODUCT','item_id':'shopify_US_123_456','product_id':'123','variant_id':'456','status':'APPROVE','confirmed_value':'Black color'}
        source={'shopify_product_id':'123','shopify_variant_id':'456'}
        self.assertEqual(validate(row,source),'VALID')

if __name__=='__main__':unittest.main()

class RetryFormerInvalidValues(unittest.TestCase):
    def test_previous_invalid_color_value_revalidated(self):
        row={'attribute':'COLOR','scope':'ITEM','item_id':'shopify_US_123_456','product_id':'123','variant_id':'456','status':'INVALID_VALUE','confirmed_value':'Xanh dương'}
        self.assertEqual(validate(row,{'shopify_product_id':'123','shopify_variant_id':'456'}),'VALID')

    def test_previous_invalid_pattern_value_revalidated(self):
        row={'attribute':'PATTERN','scope':'PRODUCT','item_id':'shopify_US_123_456','product_id':'123','variant_id':'456','status':'INVALID_VALUE','confirmed_value':'Black color'}
        self.assertEqual(validate(row,{'shopify_product_id':'123','shopify_variant_id':'456'}),'VALID')

    def test_previous_invalid_material_value_revalidated(self):
        from material_sheet_sync import validate_pending
        row={'item_id':'shopify_US_123_456','shopify_product_id':'123','scope':'ITEM','resolved_style':'Polo Shirt','confirmed_material':'Cotton / Polyester blend','status':'INVALID_MATERIAL'}
        self.assertEqual(validate_pending(row),'VALID')

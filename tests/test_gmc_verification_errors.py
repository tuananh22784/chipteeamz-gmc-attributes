import unittest
from gmc_verification_errors import report_issues, reconcile, FIELDS

class ErrorSheetTests(unittest.TestCase):
    def test_match_creates_no_errors(self):
        report={'mode':'VERIFY_ONLY','results':[{'id':'shopify_US_123_456','status':'PROCESSED_MATCH','expected':{'color':'Blue'},'observed':{'color':'Blue'},'matched':{'color':True}}]}
        issues,matched=report_issues(report,timestamp='2026-12-08T10:00:00Z')
        self.assertEqual(issues,[])
        self.assertEqual(matched,{('shopify_US_123_456','color')})
    def test_mismatch_and_missing(self):
        report={'mode':'VERIFY_ONLY','results':[{'id':'shopify_US_123_456','status':'MISMATCH_OR_PROCESSING','expected':{'color':'Red','pattern':'Stripe'},'observed':{'color':'Blue','pattern':None},'matched':{'color':False,'pattern':False}}]}
        issues,_=report_issues(report)
        self.assertEqual([x['status'] for x in issues],['PROCESSED_MISMATCH','ATTRIBUTE_NOT_OBSERVED'])
    def test_write_accepted_not_error(self):
        report={'mode':'WRITE_PILOT','results':[{'id':'shopify_US_123_456','status':'INPUT_ACCEPTED','attributes':{'color':'Blue'}}]}
        self.assertEqual(report_issues(report)[0],[])
    def test_notes_preserved_and_resolved(self):
        r={key:'' for key in FIELDS};r.update(product_id='shopify_US_123_456',attribute='color',first_seen_utc='old',staff_note='check',resolution='OPEN')
        issue={**r,'status':'PROCESSED_MISMATCH','last_checked_utc':'new','staff_note':''}
        x=reconcile([r],[issue],[])[0]
        self.assertEqual((x['staff_note'],x['first_seen_utc']),('check','old'))
        y=reconcile([x],[],{('shopify_US_123_456','color')})[0]
        self.assertEqual(y['resolution'],'RESOLVED')
    def test_reject_unknown_modes(self):
        with self.assertRaises(ValueError):report_issues({'mode':'DRY_RUN','results':[]})

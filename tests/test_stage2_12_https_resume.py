"""CA retry semantics and rollback of only the existing HTTPS edge."""
import datetime
import importlib.util
from pathlib import Path
import unittest
from unittest.mock import patch

spec=importlib.util.spec_from_file_location('https_resume',Path(__file__).resolve().parents[1]/
    'ops/admin-scripts/stage2_12_keycloak_https_resume.py')
resume=importlib.util.module_from_spec(spec)
spec.loader.exec_module(resume)
NOW=datetime.datetime(2026,11,25,tzinfo=datetime.timezone.utc).timestamp()


class Edge:
    def __init__(self,bad_route=False):
        self.calls=[]
        self.bad_route=bad_route
    def run(self,code,args,*other):
        self.calls.append(args)
    def listeners(self,port,flag='-ltn'):
        return ['exact-approved-listener'] if port==443 and flag=='-ltn' else []
    def verify_binding(self,rows,ip):
        return True
    def https_status(self,ip,path):
        return 200 if self.bad_route and path=='/admin/' else 404
    def baseline(self):
        pass
    def need(self,ok,code):
        if not ok: raise RuntimeError(code)


class HttpsResumeTests(unittest.TestCase):
    def test_internal_limiter_does_not_masquerade_as_ca_429(self):
        self.assertEqual(resume.retry_gate('waiting on internal rate limiter\ndone waiting on internal rate limiter',NOW),
                         'NO_CA_RATE_LIMIT_RECORDED')

    def test_ca_deadline_pending_elapsed_and_unknown_are_distinct(self):
        prefix='HTTP 429 urn:ietf:params:acme:error:rateLimited private detail; '
        self.assertEqual(resume.retry_gate(prefix+'retry after 2026-11-25 01:00:00 UTC',NOW),
                         'CA_RETRY_AFTER_PENDING_HOLD')
        self.assertEqual(resume.retry_gate(prefix+'retry after 2026-11-24T22:00:00Z',NOW),
                         'CA_RETRY_AFTER_ELAPSED')
        for tail in ('', 'retry after 2026-11-25 01:00:00','retry after 2026-99-25 01:00:00 UTC'):
            self.assertEqual(resume.retry_gate(prefix+tail,NOW),'CA_RETRY_AFTER_UNKNOWN_HOLD')

    def test_all_ca_deadlines_are_honored(self):
        log='HTTP/2 429 retry-after: 2026-11-25T01:00:00+00:00\nHTTP 429 retry after 2026-11-24T22:00:00Z'
        self.assertEqual(resume.retry_gate(log,NOW),'CA_RETRY_AFTER_PENDING_HOLD')

    def test_success_reuses_one_service_start_and_enables_only_after_verify(self):
        edge=Edge()
        def verify():
            self.assertEqual(edge.calls,[['systemctl','start',resume.UNIT]])
        with patch.object(resume,'report'):
            resume.accept(edge,'8.8.8.8',verify)
        self.assertEqual(edge.calls,[['systemctl','start',resume.UNIT],['systemctl','enable',resume.UNIT]])

    def test_exposed_admin_rolls_back_only_edge(self):
        edge=Edge(bad_route=True)
        with patch.object(resume,'report'), self.assertRaisesRegex(RuntimeError,'KEYCLOAK_ROUTE_EXPOSED'):
            resume.accept(edge,'8.8.8.8',lambda:None)
        self.assertEqual(edge.calls,[['systemctl','start',resume.UNIT],['systemctl','stop',resume.UNIT],
                                     ['systemctl','disable',resume.UNIT]])

    def test_preservation_failure_rolls_back_before_renewal_enable(self):
        edge=Edge()
        def changed():
            raise RuntimeError('CONFIG_CHANGED_HOLD')
        with patch.object(resume,'report'), self.assertRaisesRegex(RuntimeError,'CONFIG_CHANGED_HOLD'):
            resume.accept(edge,'8.8.8.8',changed)
        self.assertNotIn(['systemctl','enable',resume.UNIT],edge.calls)
        self.assertEqual(edge.calls[-2:],[['systemctl','stop',resume.UNIT],['systemctl','disable',resume.UNIT]])

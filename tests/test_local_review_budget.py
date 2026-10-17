import os
import unittest
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace
from unittest.mock import Mock, patch
from uuid import uuid4
from app import privacy_advisor as advisor
from app.local_review_budget import review_for_request
from app.audit import PostgresAuditStore, AuditUnavailable


class LocalBudgetTests(unittest.TestCase):
    def test_budget_rejection_and_failure_never_invoke_model(self):
        with patch.dict(os.environ, {'LOCAL_PRIVACY_ADVISORY_ENABLED': 'true'}):
            for reservation, status in [('budget', 'daily_limit'), ('duplicate', 'unavailable'), ('invalid', 'unavailable')]:
                with patch.object(advisor, 'run_worker') as worker:
                    result=advisor.review('note', 'note', reserve=lambda: reservation)
                    self.assertEqual(result.status,status)
                    worker.assert_not_called()
            with patch.object(advisor, 'run_worker') as worker:
                result=advisor.review('note','note',reserve=Mock(side_effect=AuditUnavailable()))
                self.assertEqual(result.status,'unavailable')
                worker.assert_not_called()
            self.assertTrue(advisor._slot.acquire(blocking=False))
            advisor._slot.release()

    def test_http_limit_status_preserves_analysis_without_inference(self):
        from fastapi.testclient import TestClient
        from app.main import app
        from app.request_limits import RequestLimiter
        store=Mock(spec=PostgresAuditStore)
        store.reserve_local_review.return_value='budget'
        with patch.object(app.state, 'audit_store', store), patch.object(app.state, 'request_limiter', RequestLimiter()), patch.dict(os.environ, {'GATEWAY_API_KEYS':'{"tester-budget":"kkkkkkkkkkkkkkkkkkkkkkkkkkkkkkkkkkkkkkkk"}', 'LOCAL_PRIVACY_ADVISORY_ENABLED':'true'}), patch('app.main.detect_phi',return_value=[]), patch.object(advisor,'run_worker') as worker:
            response=TestClient(app).post('/analyze',json={'text':'Routine follow-up.'},headers={'X-API-Key':'k'*40})
            self.assertEqual(response.status_code,200)
            self.assertEqual(response.json()['privacy_advisory']['status'],'daily_limit')
            self.assertEqual(response.json()['policy_action'],'ALLOW')
            worker.assert_not_called()
            self.assertEqual(store.write.call_args.args[0].model_metadata['privacy_advisory']['status'],'daily_limit')

    def test_skipped_reviews_do_not_consume_allowance(self):
        reserve=Mock()
        with patch.dict(os.environ, {'LOCAL_PRIVACY_ADVISORY_ENABLED': 'false'}):
            self.assertEqual(advisor.review('note','note',reserve=reserve).status,'disabled')
        with patch.dict(os.environ, {'LOCAL_PRIVACY_ADVISORY_ENABLED': 'true'}):
            self.assertEqual(advisor.review('x'*45001,'note',reserve=reserve).status,'input_too_long')
            advisor._slot.acquire()
            try:
                self.assertEqual(advisor.review('note','note',reserve=reserve).status,'busy')
            finally: advisor._slot.release()
        reserve.assert_not_called()

    def test_request_identity_and_default_budget_are_server_controlled(self):
        store=Mock(spec=PostgresAuditStore)
        store.reserve_local_review.return_value='reserved'
        request=SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(audit_store=store)),
            state=SimpleNamespace(audit_tester_id='tester-a',audit_request_id=uuid4()))
        with patch.dict(os.environ, {'LOCAL_PRIVACY_ADVISORY_ENABLED':'true','LOCAL_PRIVACY_DAILY_REVIEWS_PER_TESTER':'100'}), patch.object(advisor,'run_worker',side_effect=TimeoutError()) as worker:
            self.assertEqual(review_for_request('note','note',request).status,'unavailable')
            store.reserve_local_review.assert_called_once_with('tester-a',request.state.audit_request_id,100)
            worker.assert_called_once()
        # A failed model attempt is reserved, never refunded.
        with patch.dict(os.environ, {'LOCAL_PRIVACY_ADVISORY_ENABLED':'true','LOCAL_PRIVACY_DAILY_REVIEWS_PER_TESTER':'bad'}), patch.object(advisor,'run_worker') as worker:
            self.assertEqual(review_for_request('note','note',request).status,'unavailable')
            worker.assert_not_called()


@unittest.skipUnless(os.environ.get('AUDIT_TEST_DATABASE_URL'), 'Requires disposable PostgreSQL')
class LocalBudgetIntegrationTests(unittest.TestCase):
    def test_hundredth_boundary_concurrency_restart_independence_and_reset(self):
        import psycopg
        database=os.environ['AUDIT_TEST_DATABASE_URL']
        testers=['local-budget-'+str(uuid4()), 'local-budget-'+str(uuid4())]
        with patch.dict(os.environ, {'DATABASE_URL':database}):
            store=PostgresAuditStore(); store.initialize()
            try:
                for _ in range(99):
                    self.assertEqual(store.reserve_local_review(testers[0],uuid4(),100),'reserved')
                with ThreadPoolExecutor(max_workers=4) as pool:
                    outcomes=list(pool.map(lambda _: PostgresAuditStore().reserve_local_review(testers[0],uuid4(),100),range(4)))
                self.assertEqual(outcomes.count('reserved'),1)
                self.assertEqual(outcomes.count('budget'),3)
                self.assertEqual(PostgresAuditStore().reserve_local_review(testers[0],uuid4(),100),'budget')
                request=uuid4()
                self.assertEqual(store.reserve_local_review(testers[1],request,100),'reserved')
                self.assertEqual(store.reserve_local_review(testers[1],request,100),'duplicate')
                self.assertEqual(store.generation_eligibility(testers[0],uuid4(),100),'eligible')
                with psycopg.connect(database) as c:
                    c.execute("UPDATE gateway_audit.local_review_attempts SET reserved_at=date_trunc('day', clock_timestamp(), 'UTC')-interval '1 second' WHERE tester_id=%s",(testers[0],))
                self.assertEqual(store.reserve_local_review(testers[0],uuid4(),100),'reserved')
            finally:
                with psycopg.connect(database) as c:
                    c.execute('DELETE FROM gateway_audit.local_review_attempts WHERE tester_id = ANY(%s)',(testers,))

"""Persistent tester budget for HTTP-triggered local reviews."""
import os
from app.audit import PostgresAuditStore, AuditUnavailable
from app.privacy_advisor import review


def review_for_request(original, masked, request):
    def reserve():
        limit = int(os.environ.get('LOCAL_PRIVACY_DAILY_REVIEWS_PER_TESTER', '100'))
        if not 1 <= limit <= 1000:
            raise AuditUnavailable('Invalid local review allowance')
        if request is None or not isinstance(request.app.state.audit_store, PostgresAuditStore):
            raise AuditUnavailable('Local review requires persistent budget storage')
        return request.app.state.audit_store.reserve_local_review(
            request.state.audit_tester_id, request.state.audit_request_id, limit)
    return review(original, masked, reserve=reserve)

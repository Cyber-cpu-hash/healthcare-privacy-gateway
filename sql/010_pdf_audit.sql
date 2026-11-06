-- Metadata only: never store PDF bytes, filenames or extracted document text.
ALTER TABLE gateway_audit.events DROP CONSTRAINT IF EXISTS events_endpoint_check;
ALTER TABLE gateway_audit.events ADD CONSTRAINT events_endpoint_check
    CHECK (endpoint IN ('/analyze', '/simulate', '/generate',
                        '/chat/open', '/chat/state', '/chat/turn', '/chat/close',
                        '/chat/pdf-text'));

"""Bounded synthetic live checks. Uses test quotas; never prints keys or responses."""
import argparse
import concurrent.futures
import http.client
import json
import socket
import ssl
import time
from pathlib import Path
from urllib.parse import urlsplit
from urllib.request import Request, urlopen
from urllib.error import HTTPError


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--base-url', required=True)
    parser.add_argument('--keys-file', required=True, help='Private JSON mapping of three tester names to keys')
    args = parser.parse_args()
    target = urlsplit(args.base_url)
    if target.scheme != 'https' or not target.hostname or target.username or target.query or target.fragment or target.path not in ('', '/'):
        parser.error('Use an HTTPS origin, without credentials, query, or path')
    keys = list(json.loads(Path(args.keys_file).read_text()).values())
    if len(keys) < 3:
        parser.error('Three independent tester keys are required')
    base = args.base_url.rstrip('/')
    note = b'{"text":"Synthetic routine note."}'

    def call(path, key=None, data=None, extra=None):
        headers = {'Content-Type': 'application/json'}
        if key:
            headers['X-API-Key'] = key
        headers.update(extra or {})
        try:
            response = urlopen(Request(base + path, data=data, headers=headers), timeout=25)
        except HTTPError as error:
            response = error
        with response:
            return response.status, response.headers, response.read()

    def expect(actual, expected, label):
        if actual != expected:
            raise RuntimeError(f'{label}: expected {expected}, received {actual}')

    expect(call('/health')[0], 200, 'trusted TLS and health')
    expect(call('/docs')[0], 200, 'Swagger')
    expect(call('/analyze', data=note)[0], 401, 'missing key')
    expect(call('/simulate', key='invalid-test-key', data=note)[0], 401, 'invalid key')
    expect(call('/analyze', keys[2], b' ' * 102401)[0], 413, 'oversized body')
    expect(call('/analyze', keys[2], b'{}', {'Content-Encoding': 'gzip'})[0], 415, 'compressed body')
    expect(call('/analyze', keys[2], b'{"text":null}')[0], 422, 'invalid schema')
    print('PASS: trusted TLS, authentication, size, encoding and schema protections')

    for index in range(10):
        expect(call('/analyze' if index % 2 else '/simulate', keys[0], note)[0], 200, 'fresh rate quota')
    status, headers, _ = call('/analyze', keys[0], note)
    expect(status, 429, 'rate limit')
    assert 1 <= int(headers['Retry-After']) <= 60
    expect(call('/simulate', keys[1], note)[0], 200, 'independent tester quota')
    print('PASS: 10/minute quota shared across endpoints, Retry-After, independent keys')

    def partial_upload():
        connection = http.client.HTTPSConnection(target.hostname, target.port or 443, timeout=22, context=ssl.create_default_context())
        connection.putrequest('POST', '/analyze')
        connection.putheader('X-API-Key', keys[2])
        connection.putheader('Content-Type', 'application/json')
        connection.putheader('Content-Length', '100')
        connection.endheaders(b'{')
        return connection

    connections = []
    try:
        for _ in range(2):
            connections.append(partial_upload())
        time.sleep(0.5)
        expect(call('/analyze', keys[1], note)[0], 503, 'two-request capacity')
    finally:
        for connection in connections:
            connection.close()
    time.sleep(0.5)
    slow = partial_upload()
    try:
        response = slow.getresponse()
        expect(response.status, 408, 'slow upload timeout')
        # The proxy may close an incomplete upload after sending 408 headers.
        # Its response body is not needed to verify the upload deadline.
        response.close()
    finally:
        slow.close()
    expect(call('/analyze', keys[1], note)[0], 200, 'capacity recovered')
    print('PASS: concurrency rejection, slow-upload timeout, capacity recovery')

    def closed(port):
        try:
            with socket.create_connection((target.hostname, port), timeout=3):
                return False
        except OSError:
            return True
    with concurrent.futures.ThreadPoolExecutor() as pool:
        assert all(pool.map(closed, [8000, 8080, 5432])), 'An internal port is reachable'
    print('PASS: internal ports unreachable from test host')


if __name__ == '__main__':
    main()

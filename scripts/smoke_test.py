"""Bounded real integration test. Temporary users are removed in finally.

Passwords/tokens stay in memory, never in logs, arguments, state or files.
"""
import argparse
import json
import secrets
import time
import urllib.error
import urllib.request
import uuid
import re
import boto3
from demo import NoRedirect


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--api-url', required=True)
    parser.add_argument('--pool-id', required=True)
    parser.add_argument('--client-id', required=True)
    args = parser.parse_args()
    if not re.fullmatch(r'https://[a-z0-9]+\.execute-api\.us-east-1\.amazonaws\.com/?', args.api_url):
        raise SystemExit('Unexpected API URL')
    session = boto3.Session(region_name='us-east-1')
    if session.client('sts').get_caller_identity()['Account'] != '290592125481':
        raise SystemExit('Unexpected AWS account')
    cognito = session.client('cognito-idp')
    logs = session.client('logs')
    created = []
    opener = urllib.request.build_opener(NoRedirect())
    start_ms = int(time.time() * 1000)
    export_cid = str(uuid.uuid4())
    deny_cid = str(uuid.uuid4())

    def check(ok, name):
        print(json.dumps({'check': name, 'result': 'PASS' if ok else 'FAIL'}))
        if not ok:
            raise RuntimeError(name)

    def request(method, path, token=None, body=None, cid=None):
        headers = {'Content-Type': 'application/json', 'X-Correlation-Id': cid or str(uuid.uuid4())}
        if token:
            headers['Authorization'] = 'Bearer ' + token
        for attempt in range(3):
            time.sleep(1.2)
            req = urllib.request.Request(args.api_url.rstrip('/') + path, headers=headers,
                                         data=json.dumps(body).encode() if body is not None else None,
                                         method=method)
            try:
                with opener.open(req, timeout=25) as result:
                    return result.status, json.loads(result.read()), result.headers
            except urllib.error.HTTPError as error:
                if error.code == 429 and attempt < 2:
                    time.sleep(2)
                    continue
                return error.code, {}, error.headers
        raise RuntimeError('request_retry_limit')

    try:
        auth = {}
        for label, group in [('reader', 'tenant-a:reader'), ('exporter', 'tenant-a:exporter'),
                             ('other', 'tenant-b:exporter'), ('ungrouped', None)]:
            username = 'smoke-' + uuid.uuid4().hex
            password = secrets.token_urlsafe(32) + 'aA1!'
            cognito.admin_create_user(UserPoolId=args.pool_id, Username=username,
                                      TemporaryPassword=password, MessageAction='SUPPRESS')
            created.append(username)
            cognito.admin_set_user_password(UserPoolId=args.pool_id, Username=username,
                                            Password=password, Permanent=True)
            if group:
                cognito.admin_add_user_to_group(UserPoolId=args.pool_id, Username=username, GroupName=group)
            auth[label] = cognito.initiate_auth(ClientId=args.client_id, AuthFlow='USER_PASSWORD_AUTH',
                    AuthParameters={'USERNAME': username, 'PASSWORD': password})['AuthenticationResult']
        status, _, _ = request('GET', '/customers')
        check(status == 401, 'anonymous_rejected')
        status, _, _ = request('GET', '/customers', auth['reader']['IdToken'])
        check(status in (401, 403), 'id_token_rejected')
        for label, tenant in [('reader', 'tenant-a'), ('other', 'tenant-b')]:
            status, data, _ = request('GET', '/customers', auth[label]['AccessToken'])
            rows = data.get('customers', [])
            check(status == 200 and len(rows) == 20 and all(tenant in row['name'] for row in rows),
                  label + '_tenant_isolation')
            status, data, _ = request('GET', '/customers/customer-001', auth[label]['AccessToken'])
            check(status == 200 and tenant in data.get('name', ''), label + '_customer_detail')
        status, _, _ = request('POST', '/reports/export', auth['reader']['AccessToken'], {}, deny_cid)
        check(status == 403, 'reader_export_denied')
        status, _, _ = request('GET', '/customers', auth['ungrouped']['AccessToken'])
        check(status == 403, 'missing_membership_denied')
        status, _, _ = request('POST', '/reports/export', auth['exporter']['AccessToken'], {'tenant': 'tenant-b'})
        check(status == 400, 'tenant_override_rejected')
        status, data, headers = request('POST', '/reports/export', auth['exporter']['AccessToken'], {}, export_cid)
        check(status == 200 and data == {'simulated': True, 'record_count': 20}, 'simulated_export_count_only')
        check(headers.get('x-correlation-id') == export_cid, 'response_correlation')
        found = set()
        for attempt in range(12):
            for service in ('customers', 'reports'):
                result = logs.filter_log_events(logGroupName='/aws/lambda/beyond-green-' + service,
                        startTime=start_ms, filterPattern='{ $.event = "authorization" }', limit=100)
                for event in result.get('events', []):
                    try:
                        message = json.loads(event['message'])
                    except ValueError:
                        continue
                    cid, decision = message.get('correlation_id'), message.get('decision')
                    if cid == export_cid and decision == 'ALLOW':
                        found.add(service + '_allow')
                    if cid == deny_cid and decision == 'DENY' and service == 'reports':
                        found.add('reports_deny')
            if len(found) == 3:
                break
            time.sleep(5)
        check(found == {'customers_allow', 'reports_allow', 'reports_deny'}, 'allow_deny_and_cross_service_correlation')
    except Exception as error:
        # Do not print exception messages: SDK/HTTP context may contain credentials.
        code = getattr(error, 'response', {}).get('Error', {}).get('Code', '')
        safe_code = code if re.fullmatch(r'[A-Za-z0-9_.-]{0,80}', code) else ''
        print(json.dumps({'result': 'FAIL', 'error_type': type(error).__name__, 'aws_error_code': safe_code}))
        raise SystemExit(1) from None
    finally:
        cleanup_failed = False
        for username in created:
            try:
                cognito.admin_delete_user(UserPoolId=args.pool_id, Username=username)
            except Exception:
                cleanup_failed = True
        print(json.dumps({'cleanup': 'FAIL' if cleanup_failed else 'PASS', 'temporary_user_count': len(created)}))
        if cleanup_failed:
            raise SystemExit('Temporary demo user cleanup requires attention')


if __name__ == '__main__':
    main()

"""Bounded, sequential demo; token exists only in memory. No credential logging."""
import argparse
import getpass
import json
import re
import time
import urllib.error
import urllib.request
import uuid
import boto3
from botocore import UNSIGNED
from botocore.config import Config


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--api-url', required=True)
    parser.add_argument('--client-id', required=True)
    parser.add_argument('--username', required=True)
    parser.add_argument('--exports', type=int, default=1, choices=range(1, 21))
    args = parser.parse_args()
    if not re.fullmatch(r'https://[a-z0-9]+\.execute-api\.us-east-1\.amazonaws\.com/?', args.api_url):
        parser.error('Use the default API Gateway HTTPS endpoint in us-east-1.')
    client = boto3.client('cognito-idp', region_name='us-east-1', config=Config(signature_version=UNSIGNED))
    try:
        auth = client.initiate_auth(ClientId=args.client_id, AuthFlow='USER_PASSWORD_AUTH',
                                   AuthParameters={'USERNAME': args.username, 'PASSWORD': getpass.getpass('Demo password: ')})
        token = auth['AuthenticationResult']['AccessToken']
    except Exception:
        raise SystemExit('Authentication failed or requires a challenge; no credentials printed.')
    opener = urllib.request.build_opener(NoRedirect())
    calls = [('GET', '/customers'), ('GET', '/customers/customer-001')] + [('POST', '/reports/export')] * args.exports
    for method, path in calls:
        cid = str(uuid.uuid4())
        request = urllib.request.Request(args.api_url.rstrip('/') + path, method=method,
                    data=b'{}' if method == 'POST' else None,
                    headers={'Authorization': 'Bearer ' + token, 'Content-Type': 'application/json', 'X-Correlation-Id': cid})
        started = time.monotonic()
        try:
            with opener.open(request, timeout=25) as result:
                status = result.status
                body = json.loads(result.read())
        except urllib.error.HTTPError as error:
            status, body = error.code, {}
        except Exception:
            raise SystemExit('Request failed; diagnostic details suppressed to protect credentials.')
        print(json.dumps({'method': method, 'path': path, 'status': status,
                          'latency_ms': round((time.monotonic() - started) * 1000),
                          'correlation_id': cid, 'record_count': body.get('record_count')}))
        time.sleep(0.5)


if __name__ == '__main__':
    main()

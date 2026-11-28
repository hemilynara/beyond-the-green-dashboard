import base64
import json
import os
import boto3
from common import Denied, authorize, claims_from, correlation, emit, response


def handler(event, context):
    cid = correlation(event)
    try:
        if event.get('routeKey') != 'POST /reports/export':
            return response(404, {'error': 'not_found'}, cid)
        claims = claims_from(event)
        tenant = authorize(claims, 'export', 'reports', cid)
        try:
            raw = event.get('body') or '{}'
            if len(raw) > 1024 or event.get('queryStringParameters'):
                raise ValueError()
            if event.get('isBase64Encoded'):
                raw = base64.b64decode(raw, validate=True).decode('utf-8')
            # No client-specified tenant, destination or arbitrary export filters.
            if json.loads(raw) != {}:
                raise ValueError()
        except (ValueError, UnicodeError):
            return response(400, {'error': 'expected_empty_object'}, cid)
        forwarded = {key: claims.get(key) for key in ('sub', 'token_use', 'cognito:groups')}
        result = boto3.client('lambda').invoke(
            FunctionName=os.environ['CUSTOMERS_FUNCTION'], InvocationType='RequestResponse',
            Payload=json.dumps({'operation': 'count', 'claims': forwarded,
                                'headers': {'x-correlation-id': cid}}).encode())
        payload = json.loads(result['Payload'].read())
        if result.get('FunctionError') or type(payload.get('record_count')) is not int:
            raise RuntimeError('count_failed')
        count = payload['record_count']
        if not 0 <= count <= 100 or payload.get('correlation_id') != cid:
            raise RuntimeError('invalid_count_response')
        emit('reports', 'export_completed', cid, tenant=tenant, record_count=count)
        return response(200, {'simulated': True, 'record_count': count}, cid)
    except Denied:
        return response(403, {'error': 'forbidden'}, cid)
    except Exception:
        emit('reports', 'request_failed', cid, status=500)
        return response(500, {'error': 'internal_error'}, cid)

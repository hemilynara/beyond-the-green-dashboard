import json
import os
import boto3
from common import Denied, authorize, claims_from, correlation, emit, response, valid_id


def table():
    return boto3.resource('dynamodb').Table(os.environ['TABLE_NAME'])


def query(tenant, count=False):
    args = {'KeyConditionExpression': 'tenant = :tenant',
            'ExpressionAttributeValues': {':tenant': tenant}, 'Limit': 100}
    if count:
        args['Select'] = 'COUNT'
    result = table().query(**args)
    # Fixtures are bounded to 20/tenant. Fail closed if data unexpectedly grows.
    if result.get('LastEvaluatedKey'):
        raise RuntimeError('fixture_limit_exceeded')
    if count:
        return result['Count']
    return [{'id': item['id'], 'name': item['name']} for item in result.get('Items', [])]


def handler(event, context):
    # This shape is only accepted by direct Lambda invocation. API Gateway always
    # supplies requestContext; request bodies cannot select this internal branch.
    internal = event.get('operation') == 'count' and 'requestContext' not in event
    cid = correlation(event)
    try:
        if internal:
            claims = event.get('claims', {})
            tenant = authorize(claims, 'export', 'customers', cid)
            count = query(tenant, count=True)
            emit('customers', 'count_completed', cid, tenant=tenant, record_count=count)
            return {'record_count': count, 'correlation_id': cid}
        route = event.get('routeKey')
        if route not in {'GET /customers', 'GET /customers/{id}'}:
            return response(404, {'error': 'not_found'}, cid)
        tenant = authorize(claims_from(event), 'read', 'customers', cid)
        if event.get('queryStringParameters'):
            return response(400, {'error': 'query_parameters_not_supported'}, cid)
        if route == 'GET /customers':
            return response(200, {'customers': query(tenant)}, cid)
        customer_id = (event.get('pathParameters') or {}).get('id')
        if not valid_id(customer_id):
            return response(400, {'error': 'invalid_customer_id'}, cid)
        item = table().get_item(Key={'tenant': tenant, 'id': customer_id}).get('Item')
        if not item:
            return response(404, {'error': 'not_found'}, cid)
        return response(200, {'id': item['id'], 'name': item['name']}, cid)
    except Denied:
        return response(403, {'error': 'forbidden'}, cid)
    except Exception:
        emit('customers', 'request_failed', cid, status=500)
        return response(500, {'error': 'internal_error'}, cid)

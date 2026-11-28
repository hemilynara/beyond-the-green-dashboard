import contextlib
import io
import json
import os
from pathlib import Path
import sys
import unittest
from unittest.mock import patch
import uuid

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'app'))
import common
import customers
import reports

CID = '1a9bde60-9a22-4373-b011-bab829551498'


def event(route='GET /customers', groups=None):
    return {'routeKey': route, 'headers': {'x-correlation-id': CID, 'authorization': 'SECRET-TOKEN'},
            'requestContext': {'authorizer': {'jwt': {'claims': {
                'sub': 'fictional-user', 'token_use': 'access',
                'cognito:groups': groups if groups is not None else ['tenant-a:exporter']}}}}}


class AppTests(unittest.TestCase):
    def setUp(self):
        self.logs = io.StringIO()
        self.capture = contextlib.redirect_stdout(self.logs)
        self.capture.__enter__()
        self.addCleanup(self.capture.__exit__, None, None, None)
        self.env = patch.dict(os.environ, TABLE_NAME='demo', CUSTOMERS_FUNCTION='customers')
        self.env.start()
        self.addCleanup(self.env.stop)
        self.table_patch = patch('customers.table')
        self.table = self.table_patch.start().return_value
        self.addCleanup(self.table_patch.stop)
        self.table.query.return_value = {'Items': [{'id': 'customer-001', 'name': 'Fictitious tenant-a 1'}], 'Count': 20}

    def test_list_uses_only_authenticated_tenant(self):
        result = customers.handler(event(), None)
        self.assertEqual(result['statusCode'], 200)
        self.assertEqual(self.table.query.call_args.kwargs['ExpressionAttributeValues'], {':tenant': 'tenant-a'})
        self.assertNotIn('tenant', json.loads(result['body'])['customers'][0])

    def test_tenant_b_partition(self):
        customers.handler(event(groups=['tenant-b:reader']), None)
        self.assertEqual(self.table.query.call_args.kwargs['ExpressionAttributeValues'], {':tenant': 'tenant-b'})

    def test_detail_cannot_read_other_partition(self):
        self.table.get_item.return_value = {'Item': {'id': 'customer-001', 'name': 'Fiction'}}
        e = event('GET /customers/{id}')
        e['pathParameters'] = {'id': 'customer-001', 'tenant': 'tenant-b'}
        self.assertEqual(customers.handler(e, None)['statusCode'], 200)
        self.assertEqual(self.table.get_item.call_args.kwargs['Key'], {'tenant': 'tenant-a', 'id': 'customer-001'})

    def test_missing_customer(self):
        self.table.get_item.return_value = {}
        e = event('GET /customers/{id}')
        e['pathParameters'] = {'id': 'customer-099'}
        self.assertEqual(customers.handler(e, None)['statusCode'], 404)

    def test_invalid_id(self):
        e = event('GET /customers/{id}')
        e['pathParameters'] = {'id': 'tenant-b/customer-001'}
        self.assertEqual(customers.handler(e, None)['statusCode'], 400)
        self.table.get_item.assert_not_called()

    def test_tenant_query_rejected(self):
        e = event()
        e['queryStringParameters'] = {'tenant': 'tenant-b'}
        self.assertEqual(customers.handler(e, None)['statusCode'], 400)
        self.table.query.assert_not_called()

    def test_fail_closed_memberships(self):
        for groups in ([], ['tenant-c:reader'], ['tenant-a:owner'], ['tenant-a:reader', 'tenant-b:reader'], {}, None):
            e = event()
            e['requestContext']['authorizer']['jwt']['claims']['cognito:groups'] = groups
            with self.subTest(groups=groups):
                self.assertEqual(customers.handler(e, None)['statusCode'], 403)
        self.table.query.assert_not_called()

    def test_id_token_rejected(self):
        e = event()
        e['requestContext']['authorizer']['jwt']['claims']['token_use'] = 'id'
        self.assertEqual(customers.handler(e, None)['statusCode'], 403)

    def test_missing_sub_rejected(self):
        e = event()
        del e['requestContext']['authorizer']['jwt']['claims']['sub']
        self.assertEqual(customers.handler(e, None)['statusCode'], 403)

    def test_missing_authorizer_rejected(self):
        e = event()
        e['requestContext'] = {}
        self.assertEqual(customers.handler(e, None)['statusCode'], 403)

    def test_string_groups_from_gateway(self):
        for group in ('[tenant-a:reader tenant-a:exporter]', '[tenant-a:reader, tenant-a:exporter]', '["tenant-a:reader"]', 'tenant-a:reader'):
            e = event(groups=group)
            result = customers.handler(e, None)
            self.assertEqual(result['statusCode'], 200)

    def test_export_denied_for_reader(self):
        with patch('reports.boto3.client') as client:
            self.assertEqual(reports.handler(event('POST /reports/export', ['tenant-a:reader']), None)['statusCode'], 403)
            client.assert_not_called()

    def test_export_rejects_destination_and_tenant_and_bad_json(self):
        for body in ('{"tenant":"tenant-b"}', '{"destination":"https://example.org"}', '[]', 'null', '{', 'x' * 1025):
            with self.subTest(body=body[:40]), patch('reports.boto3.client') as client:
                e = event('POST /reports/export')
                e['body'] = body
                self.assertEqual(reports.handler(e, None)['statusCode'], 400)
                client.assert_not_called()

    def test_export_base64(self):
        e = event('POST /reports/export')
        e.update(body='@@@', isBase64Encoded=True)
        self.assertEqual(reports.handler(e, None)['statusCode'], 400)

    def test_export_end_to_end_mock_aws(self):
        def invoke(**kwargs):
            forwarded = json.loads(kwargs['Payload'])
            self.assertNotIn('authorization', forwarded['headers'])
            result = customers.handler(forwarded, None)
            return {'Payload': io.BytesIO(json.dumps(result).encode())}
        with patch('reports.boto3.client') as client:
            client.return_value.invoke.side_effect = invoke
            result = reports.handler(event('POST /reports/export'), None)
        self.assertEqual(json.loads(result['body']), {'simulated': True, 'record_count': 20})
        self.assertEqual(result['headers']['x-correlation-id'], CID)
        self.assertEqual(self.table.query.call_args.kwargs['Select'], 'COUNT')
        logs = [json.loads(line) for line in self.logs.getvalue().splitlines()]
        self.assertEqual({line['service'] for line in logs}, {'customers', 'reports'})
        self.assertTrue(all(line['correlation_id'] == CID for line in logs))

    def test_count_reauthorizes_reader(self):
        e = {'operation': 'count', 'claims': common.claims_from(event(groups=['tenant-a:reader']))}
        self.assertEqual(customers.handler(e, None)['statusCode'], 403)
        self.table.query.assert_not_called()

    def test_external_shape_cannot_select_internal_operation(self):
        e = event()
        e['operation'] = 'count'
        e['claims'] = common.claims_from(event(groups=['tenant-b:exporter']))
        result = customers.handler(e, None)
        self.assertIn('customers', json.loads(result['body']))
        self.assertEqual(self.table.query.call_args.kwargs['ExpressionAttributeValues'], {':tenant': 'tenant-a'})

    def test_downstream_error_is_sanitized(self):
        with patch('reports.boto3.client') as client:
            client.return_value.invoke.return_value = {'FunctionError': 'Unhandled', 'Payload': io.BytesIO(b'{"secret":"DO-NOT-LOG"}')}
            result = reports.handler(event('POST /reports/export'), None)
        self.assertEqual(result['statusCode'], 500)
        self.assertNotIn('DO-NOT-LOG', self.logs.getvalue() + result['body'])

    def test_database_error_is_sanitized(self):
        self.table.query.side_effect = RuntimeError('SECRET-PASSWORD')
        result = customers.handler(event(), None)
        self.assertEqual(result['statusCode'], 500)
        self.assertNotIn('SECRET-PASSWORD', self.logs.getvalue() + result['body'])

    def test_unexpected_pagination_fails_closed(self):
        self.table.query.return_value = {'Items': [], 'Count': 100, 'LastEvaluatedKey': {'id': 'customer-100'}}
        self.assertEqual(customers.handler(event(), None)['statusCode'], 500)

    def test_logs_allow_deny_without_secrets(self):
        customers.handler(event(), None)
        customers.handler(event(groups=[]), None)
        logs = self.logs.getvalue()
        self.assertNotIn('SECRET-TOKEN', logs)
        self.assertNotIn('fictional-user', logs)
        decisions = [json.loads(line)['decision'] for line in logs.splitlines()]
        self.assertEqual(decisions, ['ALLOW', 'DENY'])

    def test_correlation_sanitizes_input(self):
        value = common.correlation({'headers': {'x-correlation-id': 'SECRET\ninjected'}})
        self.assertEqual(str(uuid.UUID(value)), value)
        self.assertNotIn('SECRET', value)

    def test_response_never_cached(self):
        self.assertEqual(customers.handler(event(), None)['headers']['cache-control'], 'no-store')


if __name__ == '__main__':
    unittest.main()

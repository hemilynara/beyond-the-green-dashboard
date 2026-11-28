"""Security boundaries of the proposed policy; not an AWS IAM simulator."""
import fnmatch
import json
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]
POLICY = json.loads((ROOT / 'infra/bootstrap/plan-policy.json').read_text())
BUCKET = 'arn:aws:s3:::beyond-green-tfstate-290592125481-us-east-1'


def allows(action, resource, context=None):
    context = context or {}
    for statement in POLICY['Statement']:
        if statement['Effect'] != 'Allow':
            continue
        if not any(fnmatch.fnmatchcase(action.lower(), x.lower()) for x in statement['Action']):
            continue
        if not any(fnmatch.fnmatchcase(resource, x) for x in statement['Resource']):
            continue
        matched = True
        for operator, conditions in statement.get('Condition', {}).items():
            for key, values in conditions.items():
                values = values if isinstance(values, list) else [values]
                actual = context.get(key)
                if actual is None:
                    matched = False
                elif operator == 'StringEquals':
                    matched = matched and actual in values
                elif operator == 'StringLike':
                    matched = matched and any(fnmatch.fnmatchcase(actual, v) for v in values)
                else:
                    raise AssertionError('Unsupported condition in test evaluator')
        if matched:
            return True
    return False


class BootstrapTests(unittest.TestCase):
    def test_state_and_lock_scoped(self):
        state = BUCKET + '/beyond-green/demo.tfstate'
        for action in ['s3:GetObject', 's3:PutObject']:
            self.assertTrue(allows(action, state))
            self.assertFalse(allows(action, BUCKET + '/another-project/terraform.tfstate'))
            self.assertFalse(allows(action, BUCKET + '/bootstrap/terraform.tfstate'))
        self.assertFalse(allows('s3:DeleteObject', state))
        self.assertFalse(allows('s3:DeleteObjectVersion', state))
        self.assertTrue(allows('s3:DeleteObject', state + '.tflock'))

    def test_workspace_discovery_has_no_other_prefix_access(self):
        self.assertTrue(allows('s3:ListBucket', BUCKET, {'s3:prefix': 'beyond-green/workspaces/'}))
        self.assertFalse(allows('s3:ListBucket', BUCKET, {'s3:prefix': ''}))
        self.assertFalse(allows('s3:ListBucket', BUCKET, {'s3:prefix': 'other/'}))

    def test_no_application_or_iam_mutations(self):
        for statement in POLICY['Statement']:
            for action in statement['Action']:
                self.assertNotIn('*', action)
                if action.startswith('s3:'):
                    continue
                operation = action.split(':')[1]
                self.assertTrue(operation.startswith(('Get', 'List', 'Describe')) or action == 'apigateway:GET', action)
        self.assertFalse(allows('iam:PutRolePolicy', 'arn:aws:iam::290592125481:role/beyond-green-github-deploy'))
        self.assertFalse(allows('iam:PassRole', 'arn:aws:iam::290592125481:role/beyond-green-customers'))
        self.assertFalse(allows('lambda:InvokeFunction', 'arn:aws:lambda:us-east-1:290592125481:function:beyond-green-customers'))

    def test_region_and_function_scope(self):
        resource = 'arn:aws:lambda:us-east-1:290592125481:function:beyond-green-customers'
        self.assertTrue(allows('lambda:GetFunction', resource, {'aws:RequestedRegion': 'us-east-1'}))
        self.assertFalse(allows('lambda:GetFunction', resource, {'aws:RequestedRegion': 'us-west-2'}))
        self.assertFalse(allows('lambda:GetFunction', resource.replace('beyond-green-customers', 'unrelated'), {'aws:RequestedRegion': 'us-east-1'}))

    def test_no_global_discovery_except_logs(self):
        for statement in POLICY['Statement']:
            if '*' in statement['Resource']:
                self.assertEqual(statement['Action'], ['logs:DescribeLogGroups'])
                self.assertEqual(statement['Condition']['StringEquals']['aws:RequestedRegion'], 'us-east-1')

    def test_trust_uses_verified_immutable_subjects(self):
        trust = json.loads((ROOT / 'docs/oidc-trust.example.json').read_text())
        subjects = trust['Statement'][0]['Condition']['StringEquals']['token.actions.githubusercontent.com:sub']
        prefix = 'repo:hemilynara@109034626/beyond-the-green-dashboard@1475111332:environment:'
        self.assertEqual(set(subjects), {prefix + 'aws-plan', prefix + 'aws-deploy'})

    def test_inline_policy_fits_role_quota(self):
        self.assertLess(len(json.dumps(POLICY, separators=(',', ':'))), 10240)

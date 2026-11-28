import json
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]


class DeployPolicyTests(unittest.TestCase):
    def setUp(self):
        self.statements = json.loads((ROOT / 'infra/bootstrap/deploy-policy.json').read_text())['Statement']
        self.by_sid = {s['Sid']: s for s in self.statements}

    def test_no_self_escalation_or_wildcard_actions(self):
        for statement in self.statements:
            self.assertTrue(all('*' not in a for a in statement['Action']))
            for resource in statement['Resource']:
                self.assertNotIn('role/beyond-green-github-deploy', resource)
        self.assertEqual(set(self.by_sid['ManageRuntimeRoles']['Resource']), {
            'arn:aws:iam::290592125481:role/beyond-green-customers',
            'arn:aws:iam::290592125481:role/beyond-green-reports'})
        self.assertEqual(self.by_sid['PassRuntimeRolesOnlyToLambda']['Condition'],
                         {'StringEquals': {'iam:PassedToService': 'lambda.amazonaws.com'}})

    def test_all_regional_changes_are_region_limited(self):
        for statement in self.statements:
            if not all(a.startswith('iam:') for a in statement['Action']):
                self.assertEqual(statement['Condition']['StringEquals']['aws:RequestedRegion'], 'us-east-1')

    def test_test_users_require_project_tag_and_no_unbounded_scan(self):
        self.assertEqual(self.by_sid['TestDemoAuthentication']['Condition']['StringEquals']['aws:ResourceTag/Project'], 'beyond-green')
        actions = {a for s in self.statements for a in s['Action']}
        self.assertNotIn('dynamodb:Scan', actions)
        self.assertNotIn('lambda:InvokeFunction', actions)
        self.assertNotIn('logs:StartQuery', actions)

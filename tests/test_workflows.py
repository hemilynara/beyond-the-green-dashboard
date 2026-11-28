import json
from pathlib import Path
import unittest
import yaml

ROOT = Path(__file__).resolve().parents[1]


class WorkflowTests(unittest.TestCase):
    def workflow(self, name):
        # BaseLoader retains the YAML 1.2 `on` key instead of coercing to boolean.
        return yaml.load((ROOT / '.github/workflows' / name).read_text(), Loader=yaml.BaseLoader)

    def test_deploy_is_manual_and_sha_bound(self):
        w = self.workflow('terraform-deploy.yml')
        self.assertEqual(set(w['on']), {'workflow_dispatch'})
        job = w['jobs']['deploy']
        self.assertEqual(job['environment'], 'aws-deploy')
        self.assertIn("inputs.confirmation == 'APPLY'", job['if'])
        self.assertIn('inputs.approved_sha == github.sha', job['if'])
        self.assertIn("refs/heads/main", job['if'])

    def test_pr_has_no_aws_credentials(self):
        w = self.workflow('terraform-plan.yml')
        self.assertNotIn('id-token', w['permissions'])
        self.assertNotIn('configure-aws-credentials', str(w['jobs']['validate']))
        self.assertIn("github.event_name == 'workflow_dispatch'", w['jobs']['plan']['if'])

    def test_actions_pinned_and_no_static_credentials(self):
        for path in (ROOT / '.github/workflows').glob('*.yml'):
            w = self.workflow(path.name)
            for job in w['jobs'].values():
                for step in job['steps']:
                    if 'uses' in step:
                        self.assertRegex(step['uses'], r'@[a-f0-9]{40}$')
                        if 'configure-aws-credentials' in step['uses']:
                            self.assertEqual(step['with']['role-to-assume'], 'arn:aws:iam::290592125481:role/beyond-green-github-deploy')
                            self.assertNotIn('aws-access-key-id', step['with'])
            self.assertNotIn('terraform destroy', path.read_text())

    def test_plan_session_cannot_deploy_with_shared_role(self):
        w = self.workflow('terraform-plan.yml')
        step = next(s for s in w['jobs']['plan']['steps'] if 'configure-aws-credentials' in s.get('uses', ''))
        policy = json.loads(step['with']['inline-session-policy'])
        self.assertLessEqual(len(json.dumps(policy, separators=(',', ':'))), 2048)
        for statement in policy['Statement']:
            for action in statement['Action']:
                self.assertTrue(action.split(':')[1].startswith(('Get', 'List', 'Describe')) or action in ['apigateway:GET', 's3:PutObject', 's3:DeleteObject'])
        writes = [s for s in policy['Statement'] if 's3:PutObject' in s['Action'] or 's3:DeleteObject' in s['Action']]
        self.assertTrue(all('/beyond-green/demo.tfstate' in s['Resource'] for s in writes))

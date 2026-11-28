"""Manual, post-deploy administrative operation. Never run automatically."""
import argparse
import getpass
import secrets
import boto3


def main():
    parser = argparse.ArgumentParser(description='Create a fictional demo user (writes to Cognito).')
    parser.add_argument('--pool-id', required=True)
    parser.add_argument('--username', required=True)
    parser.add_argument('--group', required=True, choices=['tenant-a:reader', 'tenant-a:exporter', 'tenant-b:reader', 'tenant-b:exporter'])
    parser.add_argument('--confirm-create', action='store_true', required=True)
    args = parser.parse_args()
    if not args.pool_id.startswith('us-east-1_'):
        parser.error('Pool must be in us-east-1')
    password = getpass.getpass('New demo password (16+ characters; never saved): ')
    if len(password) < 16 or not all((any(c.islower() for c in password), any(c.isupper() for c in password), any(c.isdigit() for c in password), any(not c.isalnum() for c in password))):
        parser.error('Password must include lowercase, uppercase, number and symbol, with 16+ characters.')
    session = boto3.Session(region_name='us-east-1')
    if session.client('sts').get_caller_identity()['Account'] != '290592125481':
        parser.error('Unexpected AWS account')
    client = session.client('cognito-idp')
    try:
        client.admin_create_user(UserPoolId=args.pool_id, Username=args.username,
                                 TemporaryPassword=secrets.token_urlsafe(32) + 'aA1!', MessageAction='SUPPRESS')
        client.admin_set_user_password(UserPoolId=args.pool_id, Username=args.username, Password=password, Permanent=True)
        client.admin_add_user_to_group(UserPoolId=args.pool_id, Username=args.username, GroupName=args.group)
    except Exception:
        raise SystemExit('Creation failed; inspect Cognito state before retrying. No secret details printed.')
    print('Demo user created with one tenant membership.')


if __name__ == '__main__':
    main()

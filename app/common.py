"""Trust JWT claims only from API Gateway, or the IAM-only reports invocation."""
import json
import re
import uuid

TENANTS = {'tenant-a', 'tenant-b'}
ROLES = {'reader', 'exporter'}


class Denied(Exception):
    pass


def emit(service, event, correlation_id, **fields):
    # Explicit field allowlist: never dump events, claims, headers or exceptions.
    allowed = {'decision', 'reason', 'action', 'tenant', 'record_count', 'status'}
    print(json.dumps(dict(service=service, event=event, correlation_id=correlation_id,
                         **{k: v for k, v in fields.items() if k in allowed}), sort_keys=True))


def correlation(event):
    value = (event.get('headers') or {}).get('x-correlation-id', '')
    try:
        return str(uuid.UUID(value))
    except (ValueError, TypeError, AttributeError):
        return str(uuid.uuid4())


def claims_from(event):
    return event.get('requestContext', {}).get('authorizer', {}).get('jwt', {}).get('claims', {})


def authorize(claims, action, service, cid):
    groups = claims.get('cognito:groups', [])
    # HTTP API v2 can represent arrays as a bracketed string (comma or space separated).
    if isinstance(groups, str):
        groups = [s.strip().strip('"') for s in re.split(r'[,\s]+', groups.strip('[]'))]
    memberships = []
    if isinstance(groups, list):
        for group in groups:
            if isinstance(group, str) and ':' in group:
                tenant, role = group.split(':', 1)
                if tenant in TENANTS and role in ROLES:
                    memberships.append((tenant, role))
    tenants = {tenant for tenant, _ in memberships}
    roles = {role for _, role in memberships}
    valid = (claims.get('token_use') == 'access' and bool(claims.get('sub'))
             and len(tenants) == 1 and bool(roles)
             and (action != 'export' or 'exporter' in roles))
    if not valid:
        emit(service, 'authorization', cid, decision='DENY', action=action, reason='invalid_membership_or_permission')
        raise Denied()
    tenant = next(iter(tenants))
    emit(service, 'authorization', cid, decision='ALLOW', action=action, tenant=tenant)
    return tenant


def response(status, body, cid):
    return {'statusCode': status, 'headers': {'content-type': 'application/json',
            'cache-control': 'no-store', 'x-correlation-id': cid},
            'body': json.dumps(body)}


def valid_id(value):
    return isinstance(value, str) and re.fullmatch(r'customer-[0-9]{3}', value) is not None

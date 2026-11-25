"""Read-only latest connection diagnostic. Only aggregate fixed codes; no credentials."""
import collections
import json
import os
import re
import subprocess
import urllib.error
import urllib.request

CORE = '0e04af007375d82daf8f7d3b36c71abb0c784e0b'
ADDON = '0aaa709b60173dc752951143badb7617ebab4245'
ORIGIN = 'https://62.83.131.128'
ISSUER = ORIGIN + '/realms/aie-agents'
RESOURCE = ORIGIN + '/mcp'
SINCE = '2026-11-25 17:15:00 UTC'
UNTIL = '2026-11-25 17:21:00 UTC'
EVENTS = ('LOGIN_ERROR', 'CODE_TO_TOKEN_ERROR', 'REFRESH_TOKEN_ERROR', 'CLIENT_LOGIN_ERROR', 'LOGIN', 'CODE_TO_TOKEN', 'REFRESH_TOKEN')
ERRORS = ('invalid_client', 'invalid_client_credentials', 'invalid_grant', 'invalid_code', 'expired_code', 'invalid_redirect_uri', 'invalid_scope', 'invalid_request', 'invalid_target', 'pkce_verification_failed', 'code_verifier_missing', 'code_verifier_invalid', 'invalid_client_secret', 'session_not_active')
UNITS = ('ae-keycloak.service', 'ae-oauth-edge.service', 'ae-web18-browser.service')


def classify(lines):
    counts = collections.Counter()
    for line in lines:
        try:
            row = json.loads(line)
            msg = row.get('MESSAGE', '')
            if not isinstance(msg, str):
                continue
        except (ValueError, TypeError, AttributeError):
            continue
        counts['records'] += 1
        for event in EVENTS:
            if re.search(r'\btype="?' + event + r'"?(?:,|\s|$)', msg):
                counts[event] += 1
        for error in ERRORS:
            if re.search(r'\berror="?' + error + r'"?(?:,|\s|$)', msg):
                counts['error_' + error] += 1
    return dict(counts)


def public_probe():
    report = {}
    paths = {'resource': '/.well-known/oauth-protected-resource/mcp', 'oidc': '/realms/aie-agents/.well-known/openid-configuration', 'rfc8414': '/.well-known/oauth-authorization-server/realms/aie-agents'}
    for name, path in paths.items():
        try:
            with urllib.request.urlopen(ORIGIN + path, timeout=8) as response:
                doc = json.load(response)
                status = response.status
            if name == 'resource':
                report[name] = {'status': status, 'resource_match': doc.get('resource') == RESOURCE, 'issuer_match': doc.get('authorization_servers') == [ISSUER], 'scope_advertised': 'agent.mailbox' in doc.get('scopes_supported', [])}
            else:
                report[name] = {'status': status, 'issuer_match': doc.get('issuer') == ISSUER, 'token_match': doc.get('token_endpoint') == ISSUER + '/protocol/openid-connect/token', 'pkce_s256': 'S256' in doc.get('code_challenge_methods_supported', []), 'secret_post': 'client_secret_post' in doc.get('token_endpoint_auth_methods_supported', []), 'rfc9207': doc.get('authorization_response_iss_parameter_supported') is True}
        except urllib.error.HTTPError as exc:
            report[name] = {'status': exc.code}
        except Exception as exc:
            report[name] = {'failure': type(exc).__name__}
    req = urllib.request.Request(RESOURCE, data=b'{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2025-06-18","capabilities":{},"clientInfo":{"name":"aie-readonly-probe","version":"1"}}}', headers={'Content-Type':'application/json','Accept':'application/json, text/event-stream'})
    try:
        with urllib.request.urlopen(req, timeout=8) as response:
            report['unauthenticated_mcp'] = {'status': response.status}
    except urllib.error.HTTPError as exc:
        header = exc.headers.get('WWW-Authenticate', '')
        report['unauthenticated_mcp'] = {'status': exc.code, 'bearer': header.lower().startswith('bearer'), 'resource_metadata_match': ORIGIN + '/.well-known/oauth-protected-resource/mcp' in header}
    except Exception as exc:
        report['unauthenticated_mcp'] = {'failure': type(exc).__name__}
    return report


def main():
    assert os.environ.get('AE_EXPECTED_CURRENT') == CORE
    assert os.readlink('/opt/ai-agent-engine/current') == 'releases/' + CORE
    assert os.readlink('/opt/ai-agent-engine/web18-mcp/current') == 'releases/' + ADDON
    report = {'services': {}, 'events': {}}
    for unit in UNITS:
        report['services'][unit] = subprocess.run(['/usr/bin/systemctl', 'is-active', '--quiet', unit], timeout=10).returncode == 0
        proc = subprocess.run(['/usr/bin/journalctl', '-u', unit, '--since', SINCE, '--until', UNTIL, '--no-pager', '-o', 'json'], capture_output=True, timeout=25, check=False)
        report['events'][unit] = {'read_ok': proc.returncode == 0, 'counts': classify(proc.stdout.splitlines())}
    report['public_contract_from_server'] = public_probe()
    print('AIE_RECENT_OAUTH ' + json.dumps(report, sort_keys=True), flush=True)


if __name__ == '__main__':
    try:
        main()
    except Exception:
        print('AIE_RECENT_OAUTH HOLD', flush=True)
        raise SystemExit(1) from None

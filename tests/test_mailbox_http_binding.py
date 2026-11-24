"""Credential dispatch is independent of model input and HTTP route names."""
import unittest
from ai_agent_engine.mailbox_http_binding import CredentialMailboxASGI, _validated_tokens


class MailboxHTTPBindingTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.called = []
        def app(agent):
            async def handle(scope, receive, send):
                self.called.append(agent)
                await send({'type': 'http.response.start', 'status': 204, 'headers': []})
                await send({'type': 'http.response.body', 'body': b''})
            return handle
        self.router = CredentialMailboxASGI({'gpt1': app('gpt1'), 'gpt2': app('gpt2')},
            {'gpt1': 'a'*48, 'gpt2': 'b'*48}, app('lifespan'))

    async def request(self, headers, **scope):
        sent = []
        async def send(event):
            sent.append(event)
        async def receive():
            raise AssertionError('dispatcher must not read request body')
        await self.router(dict(type='http', headers=headers, **scope), receive, send)
        return sent

    async def test_credential_alone_selects_app(self):
        for agent, token in (('gpt1', 'a'*48), ('gpt2', 'b'*48)):
            events = await self.request([(b'authorization', ('Bearer '+token).encode()),
                                        (b'x-agent-id', b'gpt1')], path='/gpt1/mcp',
                                        query_string=b'agent_id=gpt1')
            self.assertEqual(events[0]['status'], 204)
            self.assertEqual(self.called[-1], agent)

    async def test_missing_wrong_duplicate_and_oversized_auth_never_dispatch(self):
        for headers in ([], [(b'authorization', b'Bearer wrong')],
                        [(b'authorization', b'Bearer '+b'a'*48),
                         (b'Authorization', b'Bearer '+b'b'*48)],
                        [(b'authorization', b'Bearer '+b'a'*500)]):
            events = await self.request(headers, path='/mcp')
            self.assertEqual(events[0]['status'], 401)
            self.assertIn((b'cache-control', b'no-store'), events[0]['headers'])
        self.assertEqual(self.called, [])

    async def test_no_raw_credentials_stored_or_rendered(self):
        rendered = repr(self.router.__dict__)
        self.assertNotIn('a'*48, rendered)
        self.assertNotIn('b'*48, rendered)

    async def test_selected_app_failure_never_falls_back(self):
        async def failed(*args):
            raise RuntimeError('synthetic app failure')
        async def unexpected(*args):
            self.fail('fallback dispatch')
        self.router = CredentialMailboxASGI({'gpt1': failed, 'gpt2': unexpected},
            {'gpt1': 'a'*48, 'gpt2': 'b'*48}, unexpected)
        with self.assertRaisesRegex(RuntimeError, 'synthetic'):
            await self.request([(b'authorization', b'Bearer '+b'a'*48)])

    async def test_invalid_and_ambiguous_credentials_rejected(self):
        for tokens in ({}, {'../other': 'a'*48}, {'gpt1': 'short'},
                       {'gpt1': 'a'*48, 'gpt2': 'a'*48}, {'gpt1': 5},
                       {'gpt1': 'a'*47+' '}, [('gpt1', 'a'*48)]):
            with self.assertRaisesRegex(ValueError, 'TRUSTED_DISTINCT') as error:
                _validated_tokens(tokens)
            self.assertNotIn('a'*48, str(error.exception))

    async def test_lifespan_is_delegated_without_http_credentials(self):
        sent = []
        async def send(event):
            sent.append(event)
        await self.router({'type': 'lifespan'}, None, send)
        self.assertEqual(self.called, ['lifespan'])

    async def test_many_provider_neutral_agent_ids_without_two_agent_limit(self):
        called = []
        def app(agent):
            async def handle(scope, receive, send):
                called.append(agent)
                await send({'type':'http.response.start','status':204,'headers':[]})
            return handle
        tokens = {f'project.worker-{i}': f'{i:064x}' for i in range(256)}
        self.router = CredentialMailboxASGI({a:app(a) for a in tokens}, tokens, app('lifespan'))
        await self.request([(b'authorization', ('Bearer '+tokens['project.worker-173']).encode())],
                           path='/gpt1/mcp', query_string=b'agent_id=gpt2')
        self.assertEqual(called, ['project.worker-173'])

    async def test_explicit_owner_route_preserves_admin_without_agent_fallback(self):
        async def owner(scope, receive, send):
            self.called.append('legacy-owner')
        apps = {'gpt1': self.router._routes[0][1], 'gpt2': self.router._routes[1][1]}
        self.router = CredentialMailboxASGI(apps, {'gpt1':'a'*48,'gpt2':'b'*48}, owner,
            owner_app=owner, owner_token='c'*48)
        await self.request([(b'authorization',b'Bearer '+b'c'*48)])
        self.assertEqual(self.called, ['legacy-owner'])
        denied = await self.request([(b'authorization',b'Bearer wrong')])
        self.assertEqual(denied[0]['status'],401)
        with self.assertRaises(ValueError):
            CredentialMailboxASGI(apps, {'gpt1':'a'*48,'gpt2':'b'*48}, owner,
                owner_app=owner, owner_token='a'*48)

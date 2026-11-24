"""Synthetic browser -> kernel -> source mailbox and crash recovery proofs."""
from contextlib import contextmanager
from itertools import count
import sqlite3
from threading import RLock
import tempfile
from pathlib import Path
import unittest
from unittest.mock import patch
from uuid import uuid4

from ai_agent_engine.agent_message_bus import AgentMessageBus, MessagePrincipal
from ai_agent_engine.chatgpt_web_cdp import CDPBrowserPort
from ai_agent_engine.chatgpt_web_mail_dispatch import ChatGPTProjectMailDispatch, Web18MailDispatchHold
from ai_agent_engine.chatgpt_web_mail_worker import ChatGPTProjectMailWorker
from ai_agent_engine.chatgpt_web_routes import ChatGPTProjectRouteRegistry, BrowserChatObservation
from ai_agent_engine.chatgpt_web_sessions import WebAgentProfile
from tests.test_chatgpt_web_web18_cdp import config, Page, PROJECT


class MailWorkerTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name)/'tasks.sqlite'
        self.profile = WebAgentProfile('owner','engine','gpt2','profile','mailbox')
        self.cfg = config()
        self.page = Page(self.cfg)
        self.opened = 0
        self.connect()
        self.routes.bind_initial(agent_id='gpt2', observation=BrowserChatObservation(
            'owner','engine','gpt2',PROJECT,self.cfg.conversation_url.rsplit('/',1)[-1],
            self.cfg.conversation_url,True))
        self.sender = MessagePrincipal('owner','engine','gpt1',frozenset({'gpt2'}))

    def connect(self):
        self.db = sqlite3.connect(self.path)
        self.lock = RLock()
        self.bus = AgentMessageBus(self.db,self.lock,owner_id='owner',project_id='engine')
        self.routes = ChatGPTProjectRouteRegistry(self.db,self.lock,
            owner_id='owner',project_id='engine',chatgpt_project_id=PROJECT,
            allowed_agents=frozenset({'gpt1','gpt2'}))
        self.dispatch = ChatGPTProjectMailDispatch(self.bus,self.routes)
        @contextmanager
        def open_page(cfg):
            self.opened += 1
            self.assertEqual(cfg.conversation_url,self.cfg.conversation_url)
            yield self.page
        self.port = CDPBrowserPort(self.profile,self.cfg,open_page=open_page)
        self.worker = ChatGPTProjectMailWorker(self.dispatch,profile=self.profile,port=self.port)

    def tearDown(self):
        self.db.close()
        self.temp.cleanup()

    def post(self):
        return self.bus.post(self.sender,recipient_id='gpt2',kind='task',body='Ping',
                             request_id='request_'+uuid4().hex)['message_id']

    def run_worker(self, mid):
        ticks = count(0)
        with patch('ai_agent_engine.chatgpt_web_cdp.time.monotonic',side_effect=lambda:next(ticks)*.3):
            return self.worker.run(mid)

    def test_browser_response_returns_via_same_writer_without_fake_ack(self):
        mid = self.post()
        result = self.run_worker(mid)
        replies = self.bus.inbox(self.sender)
        self.assertEqual(len(replies),1)
        self.assertEqual(replies[0]['body'],'Answer')
        self.assertEqual(replies[0]['in_reply_to'],mid)
        self.assertEqual(result.reply_message_id,replies[0]['message_id'])
        self.assertEqual(self.dispatch.receipt(mid).state,'REPLIED')
        self.assertFalse(result.provider_ack)
        self.assertFalse(self.bus.receipt(self.sender,message_id=mid)['provider_ack'])
        self.assertEqual(self.page.send.clicks,1)

    def test_restart_does_not_send_browser_turn_again(self):
        mid = self.post()
        first = self.run_worker(mid)
        self.db.close()
        self.connect()
        self.assertEqual(self.worker.run(mid),first)
        self.assertEqual(self.page.send.clicks,1)
        self.assertEqual(len(self.bus.inbox(self.sender)),1)

    def test_crash_after_response_persistence_resumes_reply_only(self):
        mid = self.post()
        with patch.object(self.bus,'post',side_effect=RuntimeError('simulated host crash')):
            with self.assertRaises(RuntimeError):
                self.run_worker(mid)
        self.assertEqual(self.dispatch.receipt(mid).state,'CANDIDATE')
        self.db.close()
        self.connect()
        result = self.worker.run(mid)
        self.assertEqual(result.state,'REPLIED')
        self.assertEqual(self.page.send.clicks,1)

    def test_crash_after_reply_post_is_idempotent(self):
        mid = self.post()
        with patch.object(self.dispatch,'record_reply',side_effect=RuntimeError('crash')):
            with self.assertRaises(RuntimeError):
                self.run_worker(mid)
        self.db.close()
        self.connect()
        self.worker.run(mid)
        self.assertEqual(len(self.bus.inbox(self.sender)),1)
        self.assertEqual(self.page.send.clicks,1)

    def test_unknown_browser_effect_is_never_retried_even_after_restart(self):
        mid = self.post()
        self.page.send.click_error = TimeoutError('unknown effect')
        with self.assertRaisesRegex(Web18MailDispatchHold,'BROWSER_TURN_UNCERTAIN'):
            self.run_worker(mid)
        self.db.close()
        self.connect()
        with self.assertRaisesRegex(Web18MailDispatchHold,'EXISTING_OR_UNCERTAIN_DELIVERY'):
            self.worker.run(mid)
        self.assertEqual(self.page.send.clicks,1)
        self.assertEqual(self.bus.inbox(self.sender),[])

    def test_route_mismatch_stops_before_open(self):
        self.port._config = config(conversation_url=self.cfg.conversation_url.replace(
            '12345678-1234-1234-1234-123456789abc','abcdefab-abcd-abcd-abcd-abcdefabcdef'))
        with self.assertRaisesRegex(Web18MailDispatchHold,'RECIPIENT_PORT_ROUTE_MISMATCH'):
            self.worker.run(self.post())
        self.assertEqual(self.opened,0)

    def test_completed_message_releases_destination_slot(self):
        self.run_worker(self.post())
        # Only test preparation of a fresh request; no extra synthetic response.
        ticket = self.dispatch.prepare(self.post())
        self.assertEqual(self.dispatch.receipt(ticket.message_id).state,'PREPARED')

    def test_tampered_saved_response_never_posts_a_second_reply(self):
        mid = self.post()
        self.run_worker(mid)
        with self.db:
            self.db.execute("UPDATE ae_web18_mail_responses SET response='tampered' WHERE message_id=?", (mid,))
        with self.assertRaisesRegex(Web18MailDispatchHold,'RESPONSE_EVIDENCE_MISMATCH'):
            self.worker.run(mid)
        self.assertEqual(len(self.bus.inbox(self.sender)),1)
        self.assertEqual(self.page.send.clicks,1)

    def test_wrong_recipient_profile_refused(self):
        with self.assertRaisesRegex(Web18MailDispatchHold,'TRUSTED_RECIPIENT_PORT_REQUIRED'):
            ChatGPTProjectMailWorker(self.dispatch,profile=WebAgentProfile(
                'other','engine','gpt2','profile','mailbox'),port=self.port)

    def test_existing_legacy_dispatch_schema_is_migrated_without_losing_intent(self):
        mid = self.post()
        ticket = self.dispatch.prepare(mid)
        attempt = 'a'*64
        self.dispatch.mark_send_unknown(ticket,attempt_sha256=attempt)
        with self.db:
            self.db.execute('DROP INDEX ae_web18_one_unsettled_per_destination')
            self.db.execute('ALTER TABLE ae_web18_mail_dispatch DROP COLUMN reply_message_id')
        self.db.close()
        self.connect()
        self.assertEqual(self.dispatch.receipt(mid).state,'UNKNOWN_SEND')
        with self.assertRaisesRegex(Web18MailDispatchHold,'EXISTING_OR_UNCERTAIN_DELIVERY'):
            self.worker.run(mid)
        self.assertEqual(self.opened,0)

    @unittest.skipUnless(__import__('os').environ.get('AE_WEB18_CHROMIUM_SMOKE') == '1',
                         'requires opt-in disposable Chromium')
    def test_real_chromium_turn_reaches_source_mailbox_without_external_network(self):
        import shutil
        import os
        from playwright.sync_api import sync_playwright
        executable = os.environ.get('AE_WEB18_CHROMIUM_EXECUTABLE') or (
            shutil.which('google-chrome') or shutil.which('chromium'))
        self.assertTrue(executable)
        html = '''<div data-testid="project-label">Project One</div>
          <div data-testid="model-label">Test model</div>
          <div data-testid="effort-label">High</div>
          <div id="prompt-textarea" contenteditable="true"></div>
          <button data-testid="send-button" onclick="
            window.sends=(window.sends||0)+1;
            const answer=document.createElement('div');
            answer.setAttribute('data-message-author-role','assistant');
            answer.textContent='Synthetic browser response';document.body.appendChild(answer);
            document.querySelector('[data-testid=stop-button]').hidden=false;
            setTimeout(()=>document.querySelector('[data-testid=stop-button]').hidden=true,700);
          ">Send</button><button data-testid="stop-button" hidden>Stop</button>'''
        with sync_playwright() as pw:
            browser = pw.chromium.launch(executable_path=executable,headless=True)
            try:
                context = browser.new_context(service_workers='block')
                unexpected = []
                def serve(route):
                    if route.request.url == self.cfg.conversation_url:
                        route.fulfill(status=200,content_type='text/html',body=html)
                    else:
                        unexpected.append(route.request.url)
                        route.abort()
                context.route('**/*',serve)
                page = context.new_page()
                page.goto(self.cfg.conversation_url)
                @contextmanager
                def open_page(cfg):
                    self.assertEqual(cfg,self.cfg)
                    yield page
                port = CDPBrowserPort(self.profile,self.cfg,open_page=open_page)
                worker = ChatGPTProjectMailWorker(self.dispatch,profile=self.profile,port=port)
                mid = self.post()
                reply = worker.run(mid)
                self.assertEqual(self.bus.inbox(self.sender)[0]['body'],'Synthetic browser response')
                self.assertEqual(reply.state,'REPLIED')
                self.assertEqual(page.evaluate('window.sends'),1)
                self.assertEqual(worker.run(mid),reply)
                self.assertEqual(page.evaluate('window.sends'),1)
                self.assertEqual(unexpected,[])
            finally:
                browser.close()


@unittest.skipUnless(__import__('sys').platform.startswith('linux'), 'Linux owner runtime')
class OwnerMailRuntimeTests(unittest.IsolatedAsyncioTestCase):
    async def test_owner_runtime_uses_task_writer_audit_and_durable_command_receipt(self):
        from tests.test_browser_runtime import fixture
        with tempfile.TemporaryDirectory() as folder:
            runtime, _ = fixture(Path(folder))
            try:
                status = runtime.start('request_mail_0001','Kernel mailbox test','Synthetic turn')
                db, lock = runtime.inbox._store._db(), runtime.inbox._lock
                bus = AgentMessageBus(db,lock,owner_id='owner',project_id='project')
                routes = ChatGPTProjectRouteRegistry(db,lock,owner_id='owner',project_id='project',
                    chatgpt_project_id=PROJECT,allowed_agents=frozenset({'gpt1','gpt2'}))
                cfg = config()
                routes.bind_initial(agent_id='gpt2', observation=BrowserChatObservation(
                    'owner','project','gpt2',PROJECT,cfg.conversation_url.rsplit('/',1)[-1],
                    cfg.conversation_url,True))
                sender = MessagePrincipal('owner','project','gpt1',frozenset({'gpt2'}))
                mid = bus.post(sender,recipient_id='gpt2',kind='task',body='Ping',
                               request_id='request_post_001')['message_id']
                page = Page(cfg)
                @contextmanager
                def open_page(_):
                    yield page
                profile = WebAgentProfile('owner','project','gpt2','p2','m2')
                worker = ChatGPTProjectMailWorker(ChatGPTProjectMailDispatch(bus,routes),
                    profile=profile,port=CDPBrowserPort(profile,cfg,open_page=open_page))
                result = await runtime.deliver_project_mail(worker,mid,operation_id='op_mail_0001')
                self.assertEqual(result['state'],'REPLIED')
                self.assertEqual(bus.inbox(sender)[0]['body'],'Answer')
                replay = await runtime.deliver_project_mail(worker,mid,operation_id='op_mail_0001')
                self.assertEqual(replay['status'],'ALREADY_RECORDED')
                self.assertEqual(page.send.clicks,1)
                self.assertEqual(runtime.status()['unknown_operations'],0)
                audit = db.execute('SELECT count(*) FROM web18_commands WHERE task_id=? AND outcome=?',
                                   (status['task_id'],'returned')).fetchone()[0]
                self.assertEqual(audit,1)
                await runtime.end()
                from ai_agent_engine.browser_operator import BrowserHold
                with self.assertRaisesRegex(BrowserHold,'BROWSER_TASK_HOLD'):
                    await runtime.deliver_project_mail(worker,mid,operation_id='op_mail_0002')
                self.assertEqual(page.send.clicks,1)
            finally:
                await runtime.aclose()

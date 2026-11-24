"""Real disposable Chromium, local synthetic pages; zero live traffic."""
from dataclasses import replace
import os
import shutil
import unittest

from ai_agent_engine.chatgpt_web_send_only import (
    SendPin, SendRequest, SendStatus, validate_send_receipt,
)
from ai_agent_engine.chatgpt_web_send_fixture import (
    FIXTURE_PREFIX, FixtureChromiumSendPort,
)

HTML = '''<!doctype html><meta charset="utf-8">
<textarea id="prompt-textarea"></textarea>
<button data-testid="send-button" disabled>Send</button>
<div data-message-author-role="assistant">Synthetic unrelated response</div>
<script>
window.sends = [];
const composer = document.querySelector('textarea');
const button = document.querySelector('button');
composer.addEventListener('input', () => {button.disabled = !composer.value;});
button.addEventListener('click', () => {window.sends.push(composer.value); composer.value = ''; button.disabled = true;});
</script>'''


class ObservedPage:
    """Expose only composer/button operations; fail on any other access."""

    def __init__(self, page, *, uncertain=False):
        self._page = page
        self.uncertain = uncertain
        self.selectors = []

    @property
    def url(self):
        return self._page.url

    def locator(self, selector):
        if selector not in ('textarea#prompt-textarea', 'button[data-testid="send-button"]'):
            raise AssertionError("unexpected selector")
        self.selectors.append(selector)
        locator = self._page.locator(selector)
        if self.uncertain and selector.startswith('button'):
            return UncertainButton(locator)
        return locator


class UncertainButton:
    def __init__(self, locator):
        self._locator = locator

    def __getattr__(self, name):
        return getattr(self._locator, name)

    def click(self, **kwargs):
        self._locator.click(**kwargs)
        raise TimeoutError("synthetic uncertainty after click")


@unittest.skipUnless(os.environ.get('AE_SEND_ONLY_CHROMIUM') == '1',
                     'opt-in disposable Chromium fixture')
class ChromiumSendFixtureTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from playwright.sync_api import sync_playwright
        executable = os.environ.get('AE_WEB18_CHROMIUM_EXECUTABLE') or (
            shutil.which('chromium') or shutil.which('google-chrome'))
        if not executable:
            raise RuntimeError('Chromium executable unavailable')
        cls.pw = sync_playwright().start()
        cls.addClassCleanup(cls.pw.stop)
        cls.browser = cls.pw.chromium.launch(executable_path=executable, headless=True)
        cls.addClassCleanup(cls.browser.close)

    def setUp(self):
        self.pin = SendPin('owner', 'project', 'gpt2',
                           '11111111-2222-4333-8444-555555555555', 1,
                           'msg_' + 'a'*32, 'msg_' + 'b'*32, 'c'*64)
        self.request = SendRequest(self.pin, 'Тестовое сообщение\nSecond line')
        self.url = f'{FIXTURE_PREFIX}{self.pin.conversation_id}'
        self.other = f'{FIXTURE_PREFIX}aaaaaaaa-bbbb-4ccc-8ddd-eeeeeeeeeeee'
        self.context = self.browser.new_context(service_workers='block')
        self.addCleanup(self.context.close)
        self.unexpected = []

        def serve(route):
            self.unexpected.append(route.request.url)
            route.abort()

        self.context.route('**/*', serve)
        self.page = self.context.new_page()
        self.page.goto(self.url)
        self.page.set_content(HTML)

    def tearDown(self):
        self.assertEqual(self.unexpected, [])

    def sent(self, page=None):
        # Test oracle examines synthetic input events, never assistant text.
        return (page or self.page).evaluate('window.sends')

    def send(self, page=None, **kwargs):
        observed = ObservedPage(page or self.page, **kwargs)
        port = FixtureChromiumSendPort(observed, self.pin)
        receipt = validate_send_receipt(self.request, port.send(self.request))
        return port, receipt, observed

    def test_unicode_multiline_single_send_and_no_read(self):
        port, receipt, observed = self.send()
        self.assertIs(receipt.status, SendStatus.SUBMITTED)
        self.assertEqual(self.sent(), [self.request.body])
        self.assertEqual(observed.selectors, ['textarea#prompt-textarea', 'button[data-testid="send-button"]'])
        self.assertFalse(hasattr(receipt, 'text'))
        self.assertIs(port.send(self.request).status, SendStatus.UNKNOWN_SEND)
        self.assertEqual(self.sent(), [self.request.body])

    def test_other_tab_draft_unchanged(self):
        other = self.context.new_page()
        other.goto(self.other)
        other.set_content(HTML)
        other.locator('textarea').fill('Unsent other conversation draft')
        self.assertIs(self.send()[1].status, SendStatus.SUBMITTED)
        self.assertEqual(other.locator('textarea').input_value(), 'Unsent other conversation draft')
        self.assertEqual(self.sent(other), [])

    def test_existing_drafts_never_overwritten(self):
        for draft in ('Existing draft', '   '):
            with self.subTest(draft=draft):
                self.page.locator('textarea').fill(draft)
                self.assertIs(self.send()[1].status, SendStatus.NOT_SENT)
                self.assertEqual(self.page.locator('textarea').input_value(), draft)
                self.assertEqual(self.sent(), [])

    def test_wrong_address_never_touched(self):
        self.page.goto(self.other)
        self.page.set_content(HTML)
        self.page.locator('textarea').fill('private draft')
        _, receipt, observed = self.send()
        self.assertIs(receipt.status, SendStatus.NOT_SENT)
        self.assertEqual(observed.selectors, [])
        self.assertEqual(self.page.locator('textarea').input_value(), 'private draft')
        self.assertEqual(self.sent(), [])

    def test_wrong_pin_never_touched(self):
        observed = ObservedPage(self.page)
        port = FixtureChromiumSendPort(observed, self.pin)
        wrong = SendRequest(replace(self.pin, recipient_id='gpt1'), self.request.body)
        self.assertIs(port.send(wrong).status, SendStatus.NOT_SENT)
        self.assertEqual(observed.selectors, [])
        self.assertEqual(self.sent(), [])

    def test_ambiguous_composer_no_send(self):
        self.page.evaluate("document.body.append(document.querySelector('textarea').cloneNode())")
        self.assertIs(self.send()[1].status, SendStatus.NOT_SENT)
        self.assertEqual(self.sent(), [])

    def test_disabled_send_no_click(self):
        self.page.evaluate("document.querySelector('textarea').addEventListener('input',()=>document.querySelector('button').disabled=true)")
        self.assertIs(self.send()[1].status, SendStatus.NOT_SENT)
        self.assertEqual(self.sent(), [])
        self.assertEqual(self.page.locator('textarea').input_value(), self.request.body)

    def test_uncertain_click_not_retried(self):
        port, receipt, _ = self.send(uncertain=True)
        self.assertIs(receipt.status, SendStatus.UNKNOWN_SEND)
        self.assertIs(port.send(self.request).status, SendStatus.UNKNOWN_SEND)
        self.assertEqual(self.sent(), [self.request.body])


if __name__ == '__main__':
    unittest.main()

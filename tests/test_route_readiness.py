"""Read-only metadata tests, synthetic browser and real SQLite registry."""
from types import SimpleNamespace
from uuid import UUID
from threading import RLock
import sqlite3
import unittest

from ai_agent_engine.chatgpt_web_routes import ChatGPTProjectRouteRegistry, BrowserChatObservation, ChatRouteHold
from ai_agent_engine.chatgpt_web_route_readiness import inspect_registered_routes, _EDITOR, _DRAFT


class Locator:
    def __init__(self, page, selector):
        self.page, self.selector = page, selector

    def count(self):
        if self.selector.startswith('#challenge'):
            return int(self.page.challenge)
        if self.selector == '#__next, #root, #app':
            return 1
        if self.selector == _EDITOR and self.page.generic_only:
            return 0
        if self.selector in (_EDITOR,'[contenteditable="true"], textarea, [role="textbox"]'):
            return self.page.editors
        if self.selector == 'main':
            return 1
        raise AssertionError('unexpected locator')

    def is_visible(self):
        return True

    def nth(self, i):
        return self

    def is_editable(self):
        return self.page.editable

    def evaluate(self, script, **kwargs):
        assert self.selector in (_EDITOR, '[contenteditable="true"], textarea, [role="textbox"]') and script == _DRAFT
        self.page.reads += 1
        return self.page.draft


class Page:
    def __init__(self, url, draft=False):
        self.url, self.draft = url, draft
        self.generic_only = False
        self.challenge, self.editable, self.editors, self.reads = False, True, 1, 0

    def locator(self, selector):
        return Locator(self, selector)


class ReadinessTests(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(':memory:')
        self.addCleanup(self.db.close)
        self.reg = ChatGPTProjectRouteRegistry(self.db,RLock(),owner_id='owner',project_id='project',
            chatgpt_project_id='g-p-fixture',allowed_agents=frozenset({'alpha','beta','gamma'}))
        self.pages = [Page('https://chatgpt.com/g/g-p-fixture/project')]
        for n, agent in enumerate(('alpha','beta'),1):
            cid = str(UUID(int=n))
            url = 'https://chatgpt.com/g/g-p-fixture/c/'+cid
            self.reg.bind_initial(agent_id=agent,observation=BrowserChatObservation('owner','project',agent,'g-p-fixture',cid,url,True))
            self.pages.append(Page(url,draft=n==2))
        self.browser = SimpleNamespace(contexts=[SimpleNamespace(pages=self.pages)])

    def inspect(self, agents=('alpha','beta')):
        return inspect_registered_routes(self.reg,self.browser,agents=agents)

    def test_exact_routes_draft_status_no_db_mutation(self):
        before = self.db.total_changes
        a,b = self.inspect()
        self.assertEqual((a.route_editor,a.draft_text,b.route_editor,b.draft_text),('OBSERVED','EMPTY_TEXT','OBSERVED','PRESENT'))
        self.assertEqual(self.db.total_changes,before)
        self.assertNotIn('https:',repr((a,b)))
        self.assertEqual([p.reads for p in self.pages],[0,1,1])

    def test_missing_duplicate_and_foreign_tab(self):
        self.pages[1].url = 'https://chatgpt.com/g/foreign/c/'+str(UUID(int=1))
        self.pages.append(Page(self.pages[2].url))
        self.assertEqual([r.route_editor for r in self.inspect()],['UNVERIFIED','UNVERIFIED'])
        self.assertEqual(sum(p.reads for p in self.pages),0)

    def test_challenge_and_noneditable(self):
        self.pages[1].challenge = True
        self.pages[2].editable = False
        a,b = self.inspect()
        self.assertEqual((a.route_editor,a.draft_text,b.route_editor,b.draft_text),('UNVERIFIED','UNVERIFIED','OBSERVED','UNVERIFIED'))
        self.assertEqual(sum(p.reads for p in self.pages),0)

    def test_unknown_agent_and_unbound(self):
        with self.assertRaisesRegex(ChatRouteHold,'TRUSTED_READINESS_SCOPE_REQUIRED'):
            self.inspect(('foreign',))
        self.assertIsNone(self.inspect(('gamma',))[0].revision)
        self.assertEqual(self.inspect(('gamma',))[0].route_editor,'UNVERIFIED')

    def test_unverified_draft_never_exported(self):
        self.pages[1].draft = 'private draft'
        a = self.inspect(('alpha',))[0]
        self.assertEqual(a.draft_text,'UNVERIFIED')
        self.assertNotIn('private draft',repr(a))

    def test_duplicate_project_views_supported_for_readiness(self):
        self.pages.append(Page(self.pages[0].url))
        self.assertEqual([r.route_editor for r in self.inspect()], ['OBSERVED','OBSERVED'])

    def test_generic_editor_draft_boolean_only(self):
        self.pages[1].generic_only = True
        self.pages[2].generic_only = True
        a,b = self.inspect()
        self.assertEqual((a.draft_text,b.draft_text),('EMPTY_TEXT','PRESENT'))

    def test_generic_editor_ambiguity_holds(self):
        self.pages[1].generic_only = True
        self.pages[1].editors = 2
        self.assertEqual(self.inspect(('alpha',))[0].draft_text,'UNVERIFIED')
        self.assertEqual(self.pages[1].reads,0)

    def test_all_project_views_challenged_holds(self):
        self.pages[0].challenge = True
        duplicate = Page(self.pages[0].url)
        duplicate.challenge = True
        self.pages.append(duplicate)
        self.assertEqual([r.route_editor for r in self.inspect()], ['UNVERIFIED','UNVERIFIED'])

    def test_multiple_contexts_unverified(self):
        self.browser.contexts.append(SimpleNamespace(pages=[]))
        self.assertEqual([r.route_editor for r in self.inspect()],['UNVERIFIED','UNVERIFIED'])


if __name__ == '__main__':
    unittest.main()

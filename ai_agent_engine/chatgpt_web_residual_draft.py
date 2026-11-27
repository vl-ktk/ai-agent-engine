"""Bounded recognition of the engine's own provably undelivered residual draft.

A dispatch that starts filling the composer and then loses the confirmation
may leave our own prompt in the editor of the ordinary chat. The message may
or may not have reached the chat, so the rule "never re-send an uncertain
delivery" is kept absolutely: the uncertain delivery is never sent again and
never re-filled.

This module recognises exactly the dispatch prompt of this engine and reports
whether the task of that prompt is provably absent from the conversation. It
never discloses the draft content: the page returns only booleans, counters
and the task id of the engine's own assignment.

The host decides with `decide_residual_draft`. Only an exact engine prompt
whose task never reached the conversation may be removed from the composer;
anything else holds and is left untouched for the owner.
"""
from dataclasses import dataclass
import json
import re

PROMPT_PREFIX = "Поручение владельца AI Agent Engine для "
PROMPT_MIDDLE = "Выполни полученное задание и вызови task_submit с тем же task_id"
PROMPT_TAIL = ("Если инструмент недоступен, сообщи об этом без имитации "
               "результата.")

CLEAR_RESIDUAL_DRAFT = "CLEAR_RESIDUAL_DRAFT"
HOLD_UNKNOWN = "UNKNOWN"
HOLD_BUSY = "BUSY"
HOLD_UNVERIFIED = "UNVERIFIED"
HOLD_DELIVERED = "DELIVERED"

_TASK = re.compile(r"task_read с task_id\s+(msg_[0-9a-f]{32})")


@dataclass(frozen=True, slots=True)
class DraftVerdict:
    """What the composer holds, without disclosing its content."""

    ours: bool
    task_id: str | None


def dispatch_prompt(agent_id: str, task_id: str, token: str) -> str:
    """The exact prompt of a capability dispatch."""
    return (
        f"Поручение владельца AI Agent Engine для {agent_id.upper()}. "
        "Используй именно подключённый AI Agent Engine Workers. "
        f"Вызови task_read с task_id {task_id} и capability {token}. "
        "Выполни полученное задание и вызови task_submit с тем же task_id "
        "и capability, kind=result или error, body в формате из задания. "
        "Не повторяй временный ключ в ответе. Никаких других действий. "
        "Если инструмент недоступен, сообщи об этом без имитации результата.")


def classify_draft(text: str) -> DraftVerdict:
    """Recognise the engine's own dispatch prompt in a composer text."""
    if type(text) is not str:
        return DraftVerdict(ours=False, task_id=None)
    trimmed = text.strip()
    match = _TASK.search(trimmed)
    ours = (trimmed.startswith(PROMPT_PREFIX)
            and PROMPT_MIDDLE in trimmed
            and trimmed.endswith(PROMPT_TAIL)
            and match is not None)
    return DraftVerdict(ours=ours, task_id=match.group(1) if match else None)


def decide_residual_draft(*, ours, task_id, known_task, transcript_has_task_id,
                           transcript_scanned, generating) -> str:
    """Decide whether the residual draft may be removed from the composer.

    `known_task` states that the task id of the draft is an assignment of this
    owner and project scope addressed to this agent. `transcript_scanned`
    states that the conversation was actually searched. The decision is only
    positive when the message provably never reached the chat.
    """
    if type(ours) is not bool or type(known_task) is not bool:
        return HOLD_UNKNOWN
    if type(task_id) is not str or not task_id:
        return HOLD_UNKNOWN
    if not ours:
        return HOLD_UNKNOWN
    if not known_task:
        return HOLD_UNKNOWN
    if generating:
        return HOLD_BUSY
    if not transcript_scanned:
        return HOLD_UNVERIFIED
    if transcript_has_task_id:
        return HOLD_DELIVERED
    return CLEAR_RESIDUAL_DRAFT


_RESIDUAL_JS = """(() => {
  const PREFIX = %s;
  const MIDDLE = %s;
  const TAIL = %s;
  const shown = e => !!e && e.getClientRects().length > 0 &&
    getComputedStyle(e).visibility !== 'hidden';
  const editors = [...document.querySelectorAll(
    '[contenteditable="true"][role="textbox"]')].filter(shown);
  const editor = editors.length === 1 ? editors[0] : null;
  const text = editor ? (editor.innerText || '').trim() : '';
  const match = text.match(/task_read с task_id\\s+(msg_[0-9a-f]{32})/);
  const starts = text.startsWith(PREFIX);
  const ends = text.endsWith(TAIL);
  const middle = text.includes(MIDDLE);
  const buttons = [...document.querySelectorAll('button')].filter(shown);
  const aria = b => (((b.getAttribute('aria-label') || '') + ' ' +
    (b.getAttribute('data-testid') || '')).toLowerCase());
  const generating = buttons.some(b =>
    /stop generating|continue generating|остановить генерац|продолжить генерац/
      .test(aria(b)));
  let found = false;
  let scanned = 0;
  let insideEditor = false;
  if (match) {
    const walker = document.createTreeWalker(
      document.body, NodeFilter.SHOW_TEXT);
    while (walker && scanned < 8000) {
      const node = walker.nextNode();
      if (!node) break;
      scanned++;
      const value = node.nodeValue || '';
      if (!value || !value.includes(match[1])) continue;
      const inside = !!node.parentElement &&
        !!node.parentElement.closest('[contenteditable="true"]');
      if (inside) insideEditor = true;
      else found = true;
    }
  }
  return {
    editor_count: Math.min(99, editors.length),
    draft_starts_with_prefix: starts,
    draft_has_middle: middle,
    draft_ends_with_tail: ends,
    draft_task_id: match ? match[1] : null,
    draft_length: Math.min(9999, text.length),
    generating: generating,
    transcript_has_task_id: found,
    transcript_scanned: scanned,
    transcript_editor_only: insideEditor,
    origin_valid: location.origin === 'https://chatgpt.com'
  };
})()""" % (json.dumps(PROMPT_PREFIX, ensure_ascii=False),
       json.dumps(PROMPT_MIDDLE, ensure_ascii=False),
       json.dumps(PROMPT_TAIL, ensure_ascii=False))


def residual_draft_expression() -> str:
    """The fixed, source reviewed DOM expression of the residual draft."""
    return _RESIDUAL_JS


def inspect_residual_draft(page) -> dict:
    """Read the bounded facts of the composer and the conversation.

    Nothing of the draft leaves the page: only booleans, counters and the
    task id of an engine assignment are returned.
    """
    value = page.evaluate(_RESIDUAL_JS)
    if type(value) is not dict:
        raise ValueError("RESIDUAL_DRAFT_UNVERIFIED")
    facts = {
        "editor_count": value.get("editor_count"),
        "draft_starts_with_prefix": value.get("draft_starts_with_prefix"),
        "draft_has_middle": value.get("draft_has_middle"),
        "draft_ends_with_tail": value.get("draft_ends_with_tail"),
        "draft_task_id": value.get("draft_task_id"),
        "draft_length": value.get("draft_length"),
        "generating": value.get("generating"),
        "transcript_has_task_id": value.get("transcript_has_task_id"),
        "transcript_scanned": value.get("transcript_scanned"),
        "transcript_editor_only": value.get("transcript_editor_only"),
        "origin_valid": value.get("origin_valid"),
    }
    if (type(facts["editor_count"]) is not int
            or type(facts["draft_starts_with_prefix"]) is not bool
            or type(facts["draft_has_middle"]) is not bool
            or type(facts["draft_ends_with_tail"]) is not bool
            or type(facts["generating"]) is not bool
            or type(facts["transcript_has_task_id"]) is not bool
            or type(facts["transcript_scanned"]) is not int
            or type(facts["draft_length"]) is not int
            or type(facts["transcript_editor_only"]) is not bool
            or type(facts["origin_valid"]) is not bool
            or not (facts["draft_task_id"] is None
                    or (type(facts["draft_task_id"]) is str
                        and re.fullmatch(r"msg_[0-9a-f]{32}",
                                         facts["draft_task_id"])))):
        raise ValueError("RESIDUAL_DRAFT_UNVERIFIED")
    facts["ours"] = bool(facts["draft_starts_with_prefix"]
                         and facts["draft_has_middle"]
                         and facts["draft_ends_with_tail"]
                         and facts["draft_task_id"])
    return facts

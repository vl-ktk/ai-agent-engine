// Strict offline DOM double for TEMPORAL_DOM_JS. Never loads ChatGPT/network.
'use strict';
const fs = require('fs');
const {webcrypto} = require('crypto');
const input = JSON.parse(fs.readFileSync(0, 'utf8'));

class Element {
  constructor(tag, attributes, parent) {
    this.tag = tag;
    this.attributes = attributes;
    this.parentElement = parent;
    this.children = [];
    this.nodes = [];
    if (parent) { parent.children.push(this); parent.nodes.push(this); }
  }
  getAttribute(name) { return this.attributes[name] ?? null; }
  get innerText() {
    return this.nodes.map(x => typeof x === 'string' ? x : x.innerText).join('');
  }
  hidden() {
    return Boolean(this.attributes.hidden !== undefined ||
      (this.attributes.style || '').includes('display:none') ||
      this.parentElement?.hidden());
  }
  getClientRects() { return this.hidden() ? [] : [{}]; }
  contains(target) {
    for (let p = target; p; p = p.parentElement) if (p === this) return true;
    return false;
  }
  matches(selector) {
    if (selector === 'main') return this.tag === 'main';
    if (selector === '#prompt-textarea') return this.attributes.id === 'prompt-textarea';
    if (selector === '[contenteditable="true"][role="textbox"]')
      return this.attributes.contenteditable === 'true' && this.attributes.role === 'textbox';
    if (selector === '[data-testid^="conversation-turn"]')
      return (this.attributes['data-testid'] || '').startsWith('conversation-turn');
    if (selector === '[data-message-author-role]')
      return Object.hasOwn(this.attributes, 'data-message-author-role');
    if (selector === '[data-testid="message-body"]')
      return this.attributes['data-testid'] === 'message-body';
    if (selector === '[contenteditable="true"]')
      return this.attributes.contenteditable === 'true';
    if (selector === 'button[data-testid="stop-button"]')
      return this.tag === 'button' && this.attributes['data-testid'] === 'stop-button';
    return this.tag === selector;
  }
  querySelectorAll(selectors) {
    const choices = selectors.split(',');
    const found = [];
    const visit = node => {
      for (const child of node.children) {
        if (choices.some(selector => child.matches(selector))) found.push(child);
        visit(child);
      }
    };
    visit(this);
    return found;
  }
}

function make(node, parent) {
  if (node.tag === '#text') { parent.nodes.push(node.text); return; }
  const el = new Element(node.tag, node.attributes, parent);
  for (const child of node.children) make(child, el);
  return el;
}
const root = make(input.tree, null);
const document = {querySelectorAll: selector => {
  const result = root.querySelectorAll(selector);
  if (root.matches(selector)) result.unshift(root);
  return result;
}};
const getComputedStyle = node => ({visibility:
  (node.attributes.style || '').includes('visibility:hidden') ? 'hidden' : 'visible'});
const location = {href: input.href};
const performance = {timeOrigin: 1234567890000};

(async () => {
  const evaluate = new Function('document', 'location', 'performance', 'crypto',
    'TextEncoder', 'getComputedStyle', 'scope',
    `return (${input.script})(scope);`);
  const result = await evaluate(document, location, performance,
    webcrypto, TextEncoder, getComputedStyle, input.scope);
  process.stdout.write(JSON.stringify(result));
})().catch(() => process.exit(2));

// Small deterministic DOM test double for the real ROLE_MATCHER_JS. This is
// not a browser attestation: it exercises role and topology fail-closed logic
// offline when the CI environment cannot launch Chromium.
const fs = require('fs');
const payload = JSON.parse(fs.readFileSync(0, 'utf8'));
const elements = [];
const textNodes = [];

class Element {
  constructor(tag, attributes, parent) {
    this.tag = tag;
    this.attributes = attributes;
    this.parentElement = parent;
    this.children = [];
    if (parent) parent.children.push(this);
    elements.push(this);
  }
  get tagName() { return this.tag.toUpperCase(); }
  get textContent() {
    return this.children.map(child => child instanceof TextNode ? child.nodeValue
      : child.textContent).join('');
  }
  get childElementCount() {
    return this.children.filter(child => child instanceof Element).length;
  }
  getAttribute(name) { return this.attributes[name] ?? null; }
  hasAttribute(name) { return Object.hasOwn(this.attributes, name); }
  getBoundingClientRect() {
    if (this.tag === 'main') return {left: 0, right: 1000, width: 1000};
    const side = this.attributes['data-side'] || this.parentElement?.attributes['data-side'];
    const left = side === 'right' ? 700 : 100;
    return {left, right: left + 200, width: 200};
  }
  getClientRects() { return this.hidden() ? [] : [{}]; }
  hidden() {
    return this.attributes.style?.includes('display:none') ||
      (this.parentElement && this.parentElement.hidden());
  }
  contains(other) {
    for (let p = other; p; p = p.parentElement) if (p === this) return true;
    return false;
  }
  matches(selector) {
    const supportedRole = /^\[role="(button|tooltip|status|alert)"\]$/.exec(selector);
    if (supportedRole) return this.getAttribute('role') === supportedRole[1];
    if (selector === '[data-testid^="conversation-turn"]')
      return (this.getAttribute('data-testid') || '').startsWith('conversation-turn');
    if (selector === '[data-message-author-role]')
      return this.hasAttribute('data-message-author-role');
    if (selector === '[data-quoted="true"]')
      return this.getAttribute('data-quoted') === 'true';
    if (selector === '[data-testid*="quote"]')
      return (this.getAttribute('data-testid') || '').includes('quote');
    if (selector === '[contenteditable="true"]')
      return this.getAttribute('contenteditable') === 'true';
    return this.tag === selector;
  }
  closest(selectors) {
    const options = selectors.split(',');
    for (let p = this; p; p = p.parentElement)
      if (options.some(s => p.matches(s))) return p;
    return null;
  }
  querySelectorAll(selector) {
    const result = [];
    const options = selector.split(',');
    const visit = el => {
      for (const child of el.children) {
        if (child instanceof Element) {
          if (options.some(s => child.matches(s))) result.push(child);
          visit(child);
        }
      }
    };
    visit(this);
    return result;
  }
}
class TextNode {
  constructor(value, parent) {
    this.nodeValue = value;
    this.parentElement = parent;
    parent.children.push(this);
    textNodes.push(this);
  }
  compareDocumentPosition(other) {
    return textNodes.indexOf(this) < textNodes.indexOf(other) ? 4 : 0;
  }
}
function make(node, parent) {
  if (node.tag === '#text') return new TextNode(node.text, parent);
  const element = new Element(node.tag, node.attributes, parent);
  for (const child of node.children) make(child, element);
  return element;
}
const root = make(payload.tree, null);
const mains = elements.filter(e => e.tag === 'main');
const document = {
  querySelectorAll(selector) { return selector === 'main' ? mains : []; },
  createTreeWalker(main) {
    const relevant = textNodes.filter(n => main.contains(n.parentElement));
    let index = 0;
    return { nextNode() { return relevant[index++] || null; } };
  },
};
const NodeFilter = {SHOW_TEXT: 4};
const Node = {DOCUMENT_POSITION_FOLLOWING: 4};
const getComputedStyle = element => ({visibility:
  element.attributes.style?.includes('visibility:hidden') ? 'hidden' : 'visible'});
const result = new Function('document', 'NodeFilter', 'Node', 'getComputedStyle',
  `return (${payload.probe})()`)(document, NodeFilter, Node, getComputedStyle);
process.stdout.write(JSON.stringify(result));

// The answer's Markdown and its restored values (src/pii_pseudonymizer/web/answer.js), without a
// browser: node --test web/test/answer.test.mjs
//
// The script runs in a fresh context with a small stand-in document that records the nodes it
// is given. Every name in the texts is invented.
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { test } from 'node:test';
import vm from 'node:vm';

const code = readFileSync(new URL('../../src/pii_pseudonymizer/web/answer.js', import.meta.url), 'utf8');
const context = vm.createContext({});
vm.runInContext(code, context);
const { inlineValue, render } = context.PoyamaskAnswer;

class Element {
  constructor(tag) {
    this.tag = tag;
    this.className = '';
    this.attributes = {};
    this.children = [];
  }
  append(...nodes) { this.children.push(...nodes); }
  replaceChildren(...nodes) { this.children = nodes; }
  setAttribute(name, value) { this.attributes[name] = value; }
}
const doc = {
  createElement: (tag) => new Element(tag),
  createTextNode: (text) => ({ text }),
};

// The nodes as a string: elements as <tag>, values as [value], text as it is.
function html(node) {
  if ('text' in node) return node.text;
  if (node.value !== undefined) return `[${node.value}]`;
  const attributes = Object.entries({ ...(node.className && { class: node.className }), ...node.attributes })
    .map(([k, v]) => ` ${k}="${v}"`).join('');
  const inner = node.children.map(html).join('');
  return node.tag === 'br' || node.tag === 'hr' ? `<${node.tag}>` : `<${node.tag}${attributes}>${inner}</${node.tag}>`;
}

// The parts of an answer from a string where [[...]] is a restored value.
function parts(answer) {
  return answer.split(/(\[\[[^\]]*\]\])/).filter(Boolean).map((piece, i) =>
    piece.startsWith('[[') ? { text: piece.slice(2, -2), placeholder: `<PERSON_${i}>` } : { text: piece, placeholder: null });
}

function show(answer) {
  const container = new Element('div');
  const seen = [];
  render(container, parts(answer), (index, part) => {
    seen.push(index);
    return { value: inlineValue(part.text) };
  }, doc);
  return { html: container.children.map(html).join(''), seen };
}

test('a value that a PDF broke over two lines is shown on one line', () => {
  assert.equal(inlineValue('Zoé \nExemple'), 'Zoé Exemple');
  assert.equal(inlineValue('Zoé\n   Exemple'), 'Zoé Exemple');
  assert.equal(inlineValue('Marc Modèle'), 'Marc Modèle');
  const { html: out } = show('une rencontre avec [[Zoé \nExemple]] et [[Marc Modèle]] du Service.');
  assert.equal(out, '<p>une rencontre avec [Zoé Exemple] et [Marc Modèle] du Service.</p>');
});

test('bold, italic and inline code', () => {
  assert.equal(show('une **fiche de préparation** (*avant* la rencontre)').html,
    '<p>une <strong>fiche de préparation</strong> (<em>avant</em> la rencontre)</p>');
  assert.equal(show('__gras__ et _italique_').html, '<p><strong>gras</strong> et <em>italique</em></p>');
  assert.equal(show('**gras avec *italique* dedans**').html,
    '<p><strong>gras avec <em>italique</em> dedans</strong></p>');
  assert.equal(show('la commande `pip install *x*`').html, '<p>la commande <code>pip install *x*</code></p>');
  assert.equal(show('``un ` dedans``').html, '<p><code>un ` dedans</code></p>');
});

test('marks that open nothing stay as they are', () => {
  assert.equal(show('snake_case_name et 3 * 4 * 5').html, '<p>snake_case_name et 3 * 4 * 5</p>');
  assert.equal(show('** pas gras ** et *ouvert seulement').html, '<p>** pas gras ** et *ouvert seulement</p>');
  assert.equal(show('un \\*astérisque\\* échappé').html, '<p>un *astérisque* échappé</p>');
  assert.equal(show('`pas fermé').html, '<p>`pas fermé</p>');
});

test('restored values inside bold, italic, code and list items', () => {
  const { html: out, seen } = show(
    'Avec **[[Zoé Exemple]]** et *[[Marc Modèle]]*, voir `[[Lausanne]]`.\n\n- [[Léa]] **[[Rochat]]**\n- fin',
  );
  assert.equal(out,
    '<p>Avec <strong>[Zoé Exemple]</strong> et <em>[Marc Modèle]</em>, voir <code>[Lausanne]</code>.</p>' +
    '<ul><li>[Léa] <strong>[Rochat]</strong></li><li>fin</li></ul>');
  assert.deepEqual(seen, [0, 1, 2, 3, 4]);
});

test('a value with Markdown marks in it is never read as Markdown', () => {
  const { html: out } = show('Bonjour [[**Zoé** _Exemple_]] !');
  assert.equal(out, '<p>Bonjour [**Zoé** _Exemple_] !</p>');
});

test('line breaks and paragraphs', () => {
  assert.equal(show('ligne un\nligne deux\n\nnouveau paragraphe').html,
    '<p>ligne un<br>ligne deux</p><p>nouveau paragraphe</p>');
  assert.equal(show('\r\nWindows\r\nlignes\r\n').html, '<p>Windows<br>lignes</p>');
});

test('bullet and numbered lists, nested, with a start number', () => {
  assert.equal(show('Points :\n- un\n* deux\n+ trois').html,
    '<p>Points :</p><ul><li>un</li><li>deux</li><li>trois</li></ul>');
  assert.equal(show('3. trois\n4) quatre').html, '<ol start="3"><li>trois</li><li>quatre</li></ol>');
  assert.equal(show('1. un\n   - a\n   - b\n2. deux').html,
    '<ol><li>un<ul><li>a</li><li>b</li></ul></li><li>deux</li></ol>');
  assert.equal(show('- un\n  suite de un\n- deux\n\n- trois\n\nfin').html,
    '<ul><li>un<br>suite de un</li><li>deux</li><li>trois</li></ul><p>fin</p>');
  assert.equal(show('- puce\n1. numéro').html, '<ul><li>puce</li></ul><ol><li>numéro</li></ol>');
});

test('headings, rules and code blocks do not show raw marks', () => {
  assert.equal(show('### Conclusion\ntexte').html, '<p class="md-h md-h3">Conclusion</p><p>texte</p>');
  assert.equal(show('avant\n\n---\n\naprès').html, '<p>avant</p><hr><p>après</p>');
  assert.equal(show('```python\nx = **2**\n  y\n```\nfin').html,
    '<pre><code>x = **2**\n  y</code></pre><p>fin</p>');
});

test('links and images stay plain text', () => {
  const answer = '![](https://example.com/x.png?q=[[Zoé Exemple]]) et [lien](https://example.com)';
  assert.equal(show(answer).html,
    '<p>![](https://example.com/x.png?q=[Zoé Exemple]) et [lien](https://example.com)</p>');
});

test('every value is placed once, in order, whatever the Markdown around it', () => {
  const answers = [
    '# [[A]]\n```\n[[B]]\n```\n- [[C]]\n  - **[[D]]**\n---\n`[[E]]` _[[F]]_ \\*[[G]]',
    '```[[A]]\ncode\n```\n[[B]]',
    '[[A]][[B]]**[[C]]**[[D]]*',
  ];
  for (const answer of answers) {
    const count = parts(answer).filter((part) => part.placeholder).length;
    assert.deepEqual(show(answer).seen, [...Array(count).keys()], answer);
  }
});

test('private-use characters in the LLM text cannot fake a value slot', () => {
  const { html: out, seen } = show('faux 0 et [[Zoé]]');
  assert.equal(out, '<p>faux �0� et [Zoé]</p>');
  assert.deepEqual(seen, [0]);
});

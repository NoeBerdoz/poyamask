// The masking of src/pii_pseudonymizer/engine.py, for the browser: mask() and restore().
//
// Part of NoeBerdoz/poyamask#148. The rules of rules.js and the model
// find the personal data, then each value is replaced by a placeholder such as <PERSON_1>.
// The mapping table stays in the page. Same chunks, same merge, same numbering and the
// same restoration as Python. Offsets are UTF-16 units.

import { S, W, ci, escape, hasWord, length, lstrip, rstrip, strip } from './pyre.js';
import * as rules from './rules.js';
import { CHUNK_OVERLAP, CHUNK_WORDS, ENGINE_WORD } from './shell.js';
import { SPACE } from './unicode.js';

const types = (labels, type) => Object.fromEntries(labels.map((label) => [label, type]));

// Each label that our models can return -> the type of its placeholder (engine.py).
export const PLACEHOLDER_TYPES = {
  ...types(['person', 'full_name', 'first_name', 'middle_name', 'last_name'], 'PERSON'),
  date_of_birth: 'DATE_OF_BIRTH',
  ...types(
    [
      'address',
      'street_address',
      'building_number',
      'city',
      'state_or_region',
      'postal_code',
      'country',
      'coordinates',
    ],
    'ADDRESS',
  ),
  email: 'EMAIL',
  phone_number: 'PHONE',
  iban: 'IBAN',
  ...types(
    [
      'government_id',
      'national_id_number',
      'passport_number',
      'drivers_license_number',
      'license_number',
      'tax_id',
      'tax_number',
      'employee_id',
    ],
    'ID_NUMBER',
  ),
  ...types(['bank_account', 'account_number', 'routing_number', 'swift_bic_code'], 'BANK_ACCOUNT'),
  ...types(['payment_card', 'card_number', 'card_expiry', 'card_cvv'], 'CARD'),
  ...types(['username', 'account_id', 'sensitive_account_id'], 'USERNAME'),
  ip_address: 'IP_ADDRESS',
  ...types(['password', 'secret', 'api_key', 'access_token', 'recovery_code', 'pin'], 'SECRET'),
  ...types(
    ['date', 'time', 'sensitive_date', 'document_date', 'expiration_date', 'transaction_date'],
    'DATE',
  ),
  company: 'COMPANY',
  title: 'TITLE',
  age: 'AGE',
  ...types(['sex', 'gender'], 'GENDER'),
};
export const RULE_LABELS = ['AVS', 'IBAN', 'PHONE', 'EMAIL'];
export const MODEL_LABELS = [...new Set(Object.values(PLACEHOLDER_TYPES))]
  .filter((label) => !RULE_LABELS.includes(label))
  .sort();

// engine._PLACEHOLDER_LIKE with re.IGNORECASE: <PERSON_1>, PERSON_1, <person_1>, and inside
// brackets <PERSON-1>, <PERSON 1>. Python lowercases before it tests \w and \d there.
const caselessLabel = (label) =>
  [...label].map((char) => (char === '_' ? '_' : ci(`LETTER_${char.toLowerCase()}`))).join('');
const LABELS = [...RULE_LABELS, ...MODEL_LABELS].map(caselessLabel).join('|');
const WI = ci('WORD');
const DI = ci('DIGIT');
const SI = ci('SPACE');
export const PLACEHOLDER_LIKE = new RegExp(
  `<?(?<!${W})(?:${LABELS})_${DI}+(?!${W})>?|<${SI}*(?:${LABELS})${ci('PLACEHOLDER_SEP')}*${DI}+${SI}*>`,
  'gu',
);
const TOKEN_SEPARATORS = new RegExp(`[${SPACE}<>_\\x2d]+`, 'gu');

/** PERSON_1 for <PERSON_1>, <person-1> or < PERSON 1 >: the number a token reserves. */
export const tokenId = (token) =>
  token.replace(TOKEN_SEPARATORS, '_').replace(/^_+|_+$/g, '').toUpperCase();

const labelOf = (token) => {
  const id = tokenId(token);
  const cut = id.lastIndexOf('_');
  return cut < 0 ? id : id.slice(0, cut);
};

const SPACES = new RegExp(`${S}+`, 'gu');

// engine.EXACT_TYPES: the types whose spaces belong to the value (passwords, user names).
export const EXACT_TYPES = new Set(['SECRET', 'USERNAME']);

/**
 * The key of a value in the mapping table (engine.same_value): its accents composed (NFC),
 * each run of white space as one space, without white space at the ends. A name that a PDF
 * breaks over two lines is then the same value as on one line. The case stays.
 */
export const sameValue = (value) => strip(value.normalize('NFC').replace(SPACES, ' '));

/** Return the exact spellings recognized by restoration. */
export const placeholdersIn = (text) => new Set([...text.matchAll(PLACEHOLDER_LIKE)].map((m) => m[0]));

/** What the model finds in a text of any length. Spans may repeat or overlap. */
export async function find(text, predict, calls = { count: 0 }) {
  const words = [...text.matchAll(ENGINE_WORD)];
  const spans = [];
  for (let first = 0; first < words.length; first += CHUNK_WORDS - CHUNK_OVERLAP) {
    if (first && words.length - first <= CHUNK_OVERLAP) break;
    const chunk = words.slice(first, first + CHUNK_WORDS);
    const start = chunk[0].index;
    const last = chunk.at(-1);
    calls.count += 1;
    for (const span of await predict(text.slice(start, last.index + last[0].length))) {
      spans.push({ start: start + span.start, end: start + span.end, label: span.label });
    }
  }
  return spans;
}

const SPLIT_NAME = new RegExp(`[${SPACE}\\x2d]+`, 'u');
const NAME_SEP = ci('NAME_SEP');

const patterns = new Map();
const knownPatterns = new Map();

const cached = (cache, value, build) => {
  let regex = cache.get(value);
  if (regex === undefined) {
    regex = build(value);
    if (cache.size > 10000) cache.clear();
    cache.set(value, regex);
  }
  return regex;
};

/** Find a value of the model in the text, whole words only, ignoring the case. */
export const pattern = (value) => cached(patterns, value, buildPattern);

/**
 * Find a value of an earlier message (engine._known_pattern): as pattern() does, and also
 * with its accents decomposed or with a word broken by a hyphen at the end of a line.
 */
export const knownPattern = (value) => cached(knownPatterns, value, buildKnownPattern);

// Python matches i, I, İ and ı together under re.IGNORECASE; JavaScript's i does not.
const caseless = (escaped) => escaped.replace(/[iIİı]/g, '[iIİı]');

const wordsPattern = (words) =>
  new RegExp(`(?<!${WI})(?i:${words.join(`${NAME_SEP}+`)})(?!${WI})`, 'gu');

function buildPattern(value) {
  return wordsPattern(value.split(SPLIT_NAME).filter(Boolean).map((word) => caseless(escape(word))));
}

// engine._IN_WORD_BREAK: a hyphen at the end of a line, or a soft hyphen.
const IN_WORD_BREAK = '(?:\\x2d\\r?\\n|\\u{ad}(?:\\r?\\n)?)?';

/** One character of a value, composed (é) or decomposed (e + U+0301). */
function charPattern(char) {
  const decomposed = char.normalize('NFD');
  if (decomposed === char) return caseless(escape(char));
  return `(?:${caseless(escape(char))}|${caseless(escape(decomposed))})`;
}

function buildKnownPattern(value) {
  const words = value
    .normalize('NFC')
    .split(SPLIT_NAME)
    .filter(Boolean)
    .map((word) => [...word].map(charPattern).join(IN_WORD_BREAK));
  return wordsPattern(words);
}

function spansOf(text, patterns) {
  const spans = rules.findAll(text).map((s) => [s.start, s.end, s.label]);
  for (const [regex, label] of patterns.values()) {
    for (const m of text.matchAll(regex)) spans.push([m.index, m.index + m[0].length, label]);
  }
  return spans;
}

/** Sort the spans and join the ones that overlap: a partly masked value is a leak. */
export function merge(spans) {
  const merged = [];
  const sorted = [...spans].sort((a, b) => a[0] - b[0] || b[1] - a[1]);
  for (const [start, end, label] of sorted) {
    const last = merged.at(-1);
    if (last && start < last[1]) last[1] = Math.max(last[1], end);
    else merged.push([start, end, label]);
  }
  return merged.map(([start, end, label]) => ({ start, end, label }));
}

async function detectAll(texts, known, useModel, predict, calls) {
  const found = [];
  for (const text of texts) found.push(useModel ? await find(text, predict, calls) : []);
  const values = new Map();
  for (let t = texts.length - 1; t >= 0; t -= 1) {
    for (let s = found[t].length - 1; s >= 0; s -= 1) {
      const span = found[t][s];
      values.set(texts[t].slice(span.start, span.end), span.label);
    }
  }
  // A value of an earlier message keeps its label.
  for (const [value, label] of known) values.set(value, label);
  const earlier = new Set(known.map(([value]) => value));
  // Searched elsewhere, a one-character value would match everywhere.
  const patterns = new Map();
  for (const [value, label] of values) {
    if (length(strip(value)) > 1 && hasWord(value)) {
      patterns.set(value, [(earlier.has(value) ? knownPattern : pattern)(value), label]);
    }
  }
  return texts.map((text, t) =>
    merge([...spansOf(text, patterns), ...found[t].map((s) => [s.start, s.end, s.label])]),
  );
}

/** The spans of personal data in one text, sorted and without overlaps. */
export async function detect(text, predict) {
  return (await detectAll([text], [], true, predict, { count: 0 }))[0];
}

/** Keep issued tokens intact and mask the pieces of a detection around them. */
function* outsideIssued(text, spans, issued) {
  for (const span of spans) {
    let position = span.start;
    for (const [start, end] of issued) {
      if (end <= position) continue;
      if (start >= span.end) break;
      if (start > position) {
        // Keep whitespace that separates a value from the issued token.
        const right = position + rstrip(text.slice(position, start)).length;
        if (position < right) yield { start: position, end: right, label: span.label };
      }
      position = end;
      const tail = text.slice(position, span.end);
      position += tail.length - lstrip(tail).length;
    }
    if (position < span.end) yield { start: position, end: span.end, label: span.label };
  }
}

/**
 * Replace the personal data of the texts, and say where each value was (engine.mask).
 *
 * `known` ({placeholder: value}) and `reserved` carry a conversation. `predict(chunk)`
 * returns the model's spans of one chunk with their placeholder types.
 */
export async function mask(
  texts,
  { known = {}, reserved = [], useModel = true, keepIssued = false, predict } = {},
) {
  const knownTokens = new Map(Object.entries(known));
  const pairs = [...knownTokens].map(([token, value]) => [value, labelOf(token)]);
  const calls = { count: 0 };
  const detected = await detectAll(texts, pairs, useModel, predict, calls);

  // A text about this project can already contain <PERSON_1>: that number is skipped.
  const reservedIds = new Set(reserved);
  for (const text of texts) {
    for (const m of text.matchAll(PLACEHOLDER_LIKE)) {
      if (!(keepIssued && knownTokens.has(m[0]))) reservedIds.add(tokenId(m[0]));
    }
  }
  const taken = new Set([...reservedIds, ...[...knownTokens.keys()].map(tokenId)]);

  // A spelling already in the mapping keeps its placeholder (`exact`). Another spelling of
  // the same value (`placeholders`, by keyValue) gets the first placeholder given to that
  // value, also when a mapping of an earlier version holds several. The mapping keeps the
  // form first seen, with its white space as one space, except for the types of EXACT_TYPES.
  const keyValue = (label, value) => (EXACT_TYPES.has(label) ? value : sameValue(value));
  const exact = new Map();
  const placeholders = new Map();
  for (const [token, value] of knownTokens) {
    const label = labelOf(token);
    const spelled = JSON.stringify([label, value]);
    const k = JSON.stringify([label, keyValue(label, value)]);
    if (!exact.has(spelled)) exact.set(spelled, token);
    if (!placeholders.has(k)) placeholders.set(k, token);
  }
  const mapping = Object.fromEntries(knownTokens);
  const counts = new Map();
  const results = [];
  const located = [];
  texts.forEach((text, t) => {
    let spans = detected[t];
    const issued = [...text.matchAll(PLACEHOLDER_LIKE)]
      .filter((m) => knownTokens.has(m[0]))
      .map((m) => [m.index, m.index + m[0].length]);
    if (keepIssued) {
      spans = [...outsideIssued(text, spans, issued)];
    } else if (issued.length) {
      spans = merge([
        ...spans.map((s) => [s.start, s.end, s.label]),
        ...issued.map(([b, e]) => [b, e, labelOf(text.slice(b, e))]),
      ]);
    }
    const ruleSpans = rules.findAll(text);
    const parts = [];
    const here = [];
    let position = 0;
    for (const { start, end, label } of spans) {
      const value = text.slice(start, end);
      const spelled = JSON.stringify([label, value]);
      const k = JSON.stringify([label, keyValue(label, value)]);
      let token = exact.get(spelled) ?? placeholders.get(k);
      if (token === undefined) {
        let count = (counts.get(label) ?? 0) + 1;
        while (taken.has(`${label}_${count}`)) count += 1;
        counts.set(label, count);
        token = `<${label}_${count}>`;
        placeholders.set(k, token);
        exact.set(spelled, token);
        mapping[token] = keyValue(label, value);
      }
      const by = ruleSpans.some((r) => start < r.end && r.start < end) ? 'rule' : 'model';
      here.push({ start, end, label, placeholder: token, by });
      parts.push(text.slice(position, start), token);
      position = end;
    }
    results.push(parts.join('') + text.slice(position));
    located.push(here);
  });

  return { texts: results, mapping, spans: located, modelCalls: calls.count, reserved: reservedIds };
}

/** The response as [text, placeholder] parts, and the placeholders left as they are. */
export function restoreParts(response, mapping, sent) {
  const literal = new Set(sent.flatMap((text) => [...placeholdersIn(text)]));
  const unknown = [];
  const parts = [];
  let position = 0;
  for (const m of response.matchAll(PLACEHOLDER_LIKE)) {
    const token = m[0];
    if (Object.hasOwn(mapping, token)) {
      parts.push([response.slice(position, m.index), null], [mapping[token], token]);
      position = m.index + token.length;
    } else if (!literal.has(token) && !unknown.includes(token)) {
      unknown.push(token);
    }
  }
  parts.push([response.slice(position), null]);
  return [parts.filter(([text, token]) => text || token), unknown];
}

/** The response with the real values put back, and the placeholders left as they are. */
export function restore(response, mapping, sent) {
  const [parts, unknown] = restoreParts(response, mapping, sent);
  return [parts.map(([text]) => text).join(''), unknown];
}

/** The model's spans of one chunk with their placeholder types, as engine.ask_model gives. */
export const typed = (predict) => async (chunk) =>
  (await predict(chunk)).map((span) => ({ ...span, label: PLACEHOLDER_TYPES[span.label] }));

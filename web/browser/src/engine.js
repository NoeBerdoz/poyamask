// The masking of src/pii_pseudonymizer/engine.py, for the browser: mask() and restore().
//
// Part of NoeBerdoz/poyamask#148. The rules of rules.js and the model
// find the personal data, then each value is replaced by a placeholder such as <PERSON_1>.
// The mapping table stays in the page. Same chunks, same merge, same numbering and the
// same restoration as Python. Offsets are UTF-16 units.

import { S, W, ci, escape, hasWord, length, lstrip, rstrip, strip } from './pyre.js';
import * as rules from './rules.js';
import { CHUNK_OVERLAP, CHUNK_WORDS, ENGINE_WORD } from './shell.js';
import { IGNORECASE, MARKS, SPACE } from './unicode.js';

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
 * The key of a value in the mapping table (engine.same_value): each run of white space as
 * one space, without white space at the ends. A name that a PDF breaks over two lines is
 * then the same value as on one line. The case stays.
 */
export const sameValue = (value) => strip(value.replace(SPACES, ' '));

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

const NAME_SEP = ci('NAME_SEP');
// engine._JOINS_PREVIOUS: combining marks, and the vowels and final consonants of a Hangul
// syllable written as separate jamo, belong to the character before them.
const JOINS_PREVIOUS = new RegExp(`^[${MARKS}\\u{1161}-\\u{1175}\\u{11a8}-\\u{11c2}]`, 'u');
const MARK = new RegExp(`^[${MARKS}]`, 'u');
// engine._INSIDE: a mark or a soft hyphen goes on with the word it is in.
const INSIDE = new RegExp(`^[${MARKS}\\u{ad}]`, 'u');
// engine._LETTER_OR_DIGIT: Python's \w with re.IGNORECASE.
const LETTER_OR_DIGIT = new RegExp(`^[${IGNORECASE.WORD}]`, 'u');
// engine._BREAK: a hyphen at a line end or a soft hyphen may break a word of a value.
const BREAK = '(?:\\x2d\\r?\\n|\\u{ad})?';
const PARTS = new RegExp(`[${SPACE}\\x2d]+|[^${SPACE}\\x2d]+`, 'gu');
const SEPARATORS = new RegExp(`^[${SPACE}\\x2d]+$`, 'u');
const SEPARATOR_RUNS = new RegExp(`[${SPACE}\\x2d]+`, 'gu');
const HYPHEN_BREAK = new RegExp(`^\\x2d[${SPACE}]+$`, 'u');
const EDGES = new RegExp(`^[${SPACE}\\x2d]+|[${SPACE}\\x2d]+$`, 'gu');
// engine._BROKEN: a hyphen and white space between two words, a word broken at a line end.
const BROKEN = new RegExp(`(?<=[^${SPACE}\\x2d])\\x2d[${SPACE}]+(?=[^${SPACE}\\x2d])`, 'gu');

/** The value as it is searched: in NFC, without soft hyphens (engine._searched). */
const searched = (value) => value.normalize('NFC').replaceAll('\u00ad', '');

/** The character that starts at this UTF-16 unit, and the one that ends just before it. */
const charAt = (text, unit) => String.fromCodePoint(text.codePointAt(unit));
function charBefore(text, unit) {
  const low = text.charCodeAt(unit - 1);
  const high = unit >= 2 ? text.charCodeAt(unit - 2) : 0;
  const pair = low >= 0xdc00 && low <= 0xdfff && high >= 0xd800 && high <= 0xdbff;
  return pair ? text.slice(unit - 2, unit) : text[unit - 1];
}

/**
 * An NFC copy of the text, and for each of its UTF-16 units the start and the end of the
 * characters of `text` it comes from (null, null when the text is already in NFC).
 *
 * As engine._normalized: the text is cut before each character that does not join the
 * previous one, and each piece is normalized alone. The characters that NFC leaves as they are
 * at either end of a piece keep their own place, and the others map to all that is left of the
 * piece. Python counts code points, so the ends are compared character by character.
 */
function normalized(text) {
  const copy = text.normalize('NFC');
  if (copy === text) return [text, null, null];
  const cuts = [];
  let unit = 0;
  for (const char of text) {
    if (unit === 0 || !JOINS_PREVIOUS.test(char)) cuts.push(unit);
    unit += char.length;
  }
  cuts.push(text.length);
  const pieces = [];
  const starts = [];
  const ends = [];
  // Each UTF-16 unit of `chars`, which start at `from` in the text, maps to its own character.
  const own = (chars, from) => {
    let at = from;
    for (const char of chars) {
      for (let u = 0; u < char.length; u += 1) {
        starts.push(at);
        ends.push(at + char.length);
      }
      at += char.length;
    }
  };
  for (let c = 0; c + 1 < cuts.length; c += 1) {
    const [start, end] = [cuts[c], cuts[c + 1]];
    const piece = text.slice(start, end);
    const normal = piece.normalize('NFC');
    pieces.push(normal);
    if (normal === piece) {
      own([...piece], start);
      continue;
    }
    const from = [...piece];
    const chars = [...normal];
    const same = Math.min(from.length, chars.length);
    let head = 0;
    while (head < same && from[head] === chars[head]) head += 1;
    let tail = 0;
    while (tail < same - head && from.at(-1 - tail) === chars.at(-1 - tail)) tail += 1;
    const headUnits = from.slice(0, head).join('').length;
    const tailUnits = from.slice(from.length - tail).join('').length;
    own(chars.slice(0, head), start);
    const middle = chars.slice(head, chars.length - tail).join('').length;
    for (let u = 0; u < middle; u += 1) {
      starts.push(start + headUnits);
      ends.push(end - tailUnits);
    }
    own(chars.slice(chars.length - tail), end - tailUnits);
  }
  return [pieces.join(''), starts, ends];
}

const patterns = new Map();

/** Find the letters of a value in the text, ignoring the case (engine._pattern). */
export function pattern(value) {
  let regex = patterns.get(value);
  if (regex === undefined) {
    regex = buildPattern(value);
    if (patterns.size > 10000) patterns.clear();
    patterns.set(value, regex);
  }
  return regex;
}

/** engine._pattern: the value as it is given, without its edges (see whole). */
function buildPattern(value) {
  const parts = value.replaceAll('\u00ad', '').replace(EDGES, '').match(PARTS) ?? [];
  const pattern = parts.flatMap((part) => {
    if (!SEPARATORS.test(part)) {
      return [...part].map(
        (char, i) =>
          (i && !JOINS_PREVIOUS.test(char) ? BREAK : '') +
          // Python matches i, I, İ and ı together under re.IGNORECASE; JavaScript's i does not.
          escape(char).replace(/[iIİı]/g, '[iIİı]'),
      );
    }
    return [HYPHEN_BREAK.test(part) ? `(?:${NAME_SEP}+|\\u{ad})?` : `${NAME_SEP}+`];
  });
  // The i flag of the whole regex, not a (?i:...) group: some V8 versions, Node 24's among
  // them, compile part of a long modifier group without the i, and the page runs in any browser.
  return new RegExp(pattern.join(''), 'giu');
}

/**
 * Whether text.slice(start, end) is not part of a longer word (engine._whole): no letter or
 * digit before or after it, also past marks and soft hyphens, and no end inside the marks of
 * a letter, whether its last character is the letter or one of its marks. A mark after a sign,
 * such as the variation selector of an emoji, is not part of the next word.
 */
function whole(text, start, end) {
  let before = start;
  while (before > 0 && INSIDE.test(charBefore(text, before))) {
    before -= charBefore(text, before).length;
  }
  if (before > 0 && LETTER_OR_DIGIT.test(charBefore(text, before))) return false;
  if (end < text.length && MARK.test(charAt(text, end))) {
    // The character that the marks at the end of the value belong to.
    let base = end;
    for (let char = charBefore(text, base); base > char.length && MARK.test(char); ) {
      base -= char.length;
      char = charBefore(text, base);
    }
    if (LETTER_OR_DIGIT.test(charBefore(text, base))) return false;
  }
  let after = end;
  while (after < text.length && INSIDE.test(charAt(text, after))) {
    after += charAt(text, after).length;
  }
  return !(after < text.length && LETTER_OR_DIGIT.test(charAt(text, after)));
}

/** The [start, end] of each place where the regex finds a whole value (engine._whole_matches). */
function wholeMatches(regex, text) {
  const places = [];
  let position = 0;
  for (;;) {
    regex.lastIndex = position;
    const m = regex.exec(text);
    if (m === null) return places;
    const end = m.index + m[0].length;
    if (whole(text, m.index, end)) {
      places.push([m.index, end]);
      position = end;
    } else {
      position = m.index + charAt(text, m.index).length;
    }
  }
}

/**
 * The [start, end, label] of each value of `values` (value -> label) found in the text, with
 * offsets in the original text (engine._spans_of).
 */
function valueSpans(text, values) {
  const [copy, starts, ends] = normalized(text);
  const spans = [];
  for (const [value, label] of values) {
    const form = searched(value);
    for (const [start, end] of wholeMatches(pattern(form), copy)) {
      if (starts === null) spans.push([start, end, label]);
      else spans.push([starts[start], ends[end - 1], label]);
    }
    // The value and the text as they are written: NFC composes "I" and a combining dot into
    // "İ", which no longer matches the "i" and dot of a value.
    const written = value.replaceAll('\u00ad', '');
    if (starts !== null || written !== form) {
      for (const [start, end] of wholeMatches(pattern(written), text)) spans.push([start, end, label]);
    }
  }
  return spans;
}

/**
 * The [start, end] in `text` of each place where the value is found, in order. mask() searches
 * no value without letters, but alone such a value would give an empty pattern.
 */
export function searchValue(value, text) {
  if (!searched(value).replace(SEPARATOR_RUNS, '')) return [];
  const places = new Map();
  for (const [start, end] of valueSpans(text, new Map([[value, '']]))) {
    places.set(`${start},${end}`, [start, end]);
  }
  return [...places.values()].sort((a, b) => a[0] - b[0] || a[1] - b[1]);
}

function spansOf(text, values) {
  const spans = rules.findAll(text).map((s) => [s.start, s.end, s.label]);
  return [...spans, ...valueSpans(text, values)];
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
  // Searched elsewhere, a one-character value would match everywhere.
  const searchedValues = new Map();
  for (const [value, label] of values) {
    if (length(strip(searched(value))) > 1 && hasWord(value)) searchedValues.set(value, label);
  }
  return texts.map((text, t) =>
    merge([...spansOf(text, searchedValues), ...found[t].map((s) => [s.start, s.end, s.label])]),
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
  // keyValue is engine._key and stored engine._stored: besides its white space, a value is
  // the same in another Unicode form and when a hyphen at a line end or a soft hyphen breaks
  // one of its words ("Mo- rand", as sameValue keeps "Mo-\nrand", is "Morand").
  const stored = (label, value) => (EXACT_TYPES.has(label) ? value : sameValue(value));
  const keyValue = (label, value) =>
    EXACT_TYPES.has(label) ? value : sameValue(searched(value).replace(BROKEN, ''));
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
        mapping[token] = stored(label, value);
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

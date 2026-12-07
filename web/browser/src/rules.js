// The regular expressions of src/pii_anonymizer/rules.py, for the browser.
//
// Part of NoeBerdoz/tsm-machledata-anonymizer#148. Same labels (AVS, IBAN, PHONE, EMAIL),
// same patterns, same checksums. Python's \w, \s and \d come from unicode.js, and _IBAN's
// re.IGNORECASE from Python's own classes, so both sides find the same values. Offsets
// are UTF-16 units.

import { D, W, ci, caseless, digitValue } from './pyre.js';
import { DIGIT, WORD } from './unicode.js';

const SEP = '[ .\\x2d]?';
const AVS = new RegExp(
  `(?<![${DIGIT}.])756${SEP}${D}{4}${SEP}${D}{4}${SEP}${D}{2}(?!${D})`,
  'gu',
);

const IBAN = new RegExp(
  `(?<!${ci('ASCII_DIGIT')})(?:${caseless('CH')}|${caseless('LI')})${ci('DIGIT')}{2}` +
    `(?: ?${ci('IBAN_CHAR')}){17}(?!${ci('IBAN_AFTER')})`,
  'gu',
);

const PHONE_SEP = '[ ./\\x2d]?';
const PHONE_GROUPS = `[1-9]${D}${PHONE_SEP}${D}{3}${PHONE_SEP}${D}{2}${PHONE_SEP}${D}{2}`;
const PHONE = new RegExp(
  `(?<![${WORD}+])(?:(?:\\+|00)41${PHONE_SEP}(?:\\(0\\)${PHONE_SEP})?|(?<!${W})0)` +
    `${PHONE_GROUPS}(?!${D})`,
  'gu',
);

const EMAIL = new RegExp(
  `(?<![${WORD}.%+'\\x2d])[${WORD}.%+'\\x2d]+@` +
    '(?:[A-Za-z0-9](?:[A-Za-z0-9\\x2d]*[A-Za-z0-9])?\\.)+[A-Za-z]{2,}' +
    `(?![${WORD}\\x2d])`,
  'gu',
);

/** True if the 13th digit is the EAN-13 check digit of the first 12. */
export function ean13Ok(digits) {
  const chars = [...digits];
  if (chars.length !== 13) return false;
  const values = chars.map(digitValue);
  if (values.some((value) => value === null)) return false;
  const total = values.slice(0, 12).reduce((sum, d, i) => sum + d * (i % 2 ? 3 : 1), 0);
  return (10 - (total % 10)) % 10 === values[12];
}

const ALNUM = /^[\p{L}\p{N}]$/u;

/** Python's int(char, 36) for one character, or the ValueError that Python raises. */
function base36(char) {
  const digit = digitValue(char);
  if (digit !== null) return digit;
  if (/^[A-Za-z]$/.test(char)) return parseInt(char, 36);
  throw new Error(`ValueError: invalid literal for int() with base 36: '${char}'`);
}

/** True if the IBAN (spaces removed) passes the ISO 13616 mod-97 check. */
export function ibanOk(iban) {
  const chars = [...iban.replaceAll(' ', '').toUpperCase()];
  if (chars.length < 5 || !chars.every((char) => ALNUM.test(char))) return false;
  const number = [...chars.slice(4), ...chars.slice(0, 4)].map((c) => String(base36(c))).join('');
  let rest = 0;
  for (const digit of number) rest = (rest * 10 + Number(digit)) % 97;
  return rest === 1;
}

const spansOf = (pattern, text, label, keep = () => true) =>
  [...text.matchAll(pattern)]
    .filter((match) => keep(match[0]))
    .map((match) => ({ start: match.index, end: match.index + match[0].length, label }));

export const findAvs = (text) =>
  spansOf(AVS, text, 'AVS', (value) => ean13Ok(value.replace(/[ .-]/g, '')));
export const findIban = (text) => spansOf(IBAN, text, 'IBAN', ibanOk);
export const findPhone = (text) => spansOf(PHONE, text, 'PHONE');
export const findEmail = (text) => spansOf(EMAIL, text, 'EMAIL');

/** Every identifier found in the text, sorted by position. */
export function findAll(text) {
  const spans = [...findAvs(text), ...findIban(text), ...findPhone(text), ...findEmail(text)];
  // Array.prototype.sort is stable, as Python's sorted().
  return spans.sort((a, b) => a.start - b.start || a.end - b.end);
}

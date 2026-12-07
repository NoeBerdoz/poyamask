// What Python's str and re do that JavaScript does differently, written out once.
//
// Part of NoeBerdoz/tsm-machledata-anonymizer#148. The classes come from Python itself
// (scripts/onnx/unicode_classes.py). Offsets in this page are UTF-16 units, as JavaScript
// counts them; the parity tests turn them into code points, as Python counts them.

import { DIGIT, DIGIT_ZEROS, IGNORECASE, SPACE, WORD } from './unicode.js';

export const W = `[${WORD}]`;
export const D = `[${DIGIT}]`;
export const S = `[${SPACE}]`;
export const NOT_S = `[^${SPACE}]`;

const LEADING = new RegExp(`^${S}+`, 'u');
const TRAILING = new RegExp(`${S}+$`, 'u');
const ANY_WORD = new RegExp(W, 'u');

/** str.strip(), str.lstrip(), str.rstrip() with Python's whitespace. */
export const lstrip = (text) => text.replace(LEADING, '');
export const rstrip = (text) => text.replace(TRAILING, '');
export const strip = (text) => rstrip(lstrip(text));

/** re.search(r"\w", text) is not None. */
export const hasWord = (text) => ANY_WORD.test(text);

/** len(text): code points, not UTF-16 units. */
export function length(text) {
  let count = 0;
  for (const _ of text) count += 1;
  return count;
}

/** The value of a decimal digit of any script (Python's int() of one \d character). */
export function digitValue(char) {
  const code = char.codePointAt(0);
  let low = 0;
  let high = DIGIT_ZEROS.length - 1;
  while (low <= high) {
    const middle = (low + high) >> 1;
    if (DIGIT_ZEROS[middle] <= code) low = middle + 1;
    else high = middle - 1;
  }
  const zero = DIGIT_ZEROS[high];
  if (high < 0 || code - zero > 9) return null;
  return code - zero;
}

/** A class of characters that Python matches with re.IGNORECASE on (see unicode.js). */
export const ci = (name) => `[${IGNORECASE[name]}]`;

/** An ASCII word as Python matches it with re.IGNORECASE: "CH" -> [Cc][Hh]. */
export function caseless(word) {
  return [...word]
    .map((char) => (/[a-z]/i.test(char) ? ci(`LETTER_${char.toLowerCase()}`) : escape(char)))
    .join('');
}

/** re.escape() for a JavaScript pattern with the u flag. */
export function escape(text) {
  return text.replace(/[\\^$.*+?()[\]{}|/-]/g, (char) => (char === '-' ? '\\x2d' : `\\${char}`));
}

/** Code point offsets from UTF-16 offsets in one text, and back. */
export class Offsets {
  constructor(text) {
    this.units = [0];
    for (const char of text) this.units.push(this.units.at(-1) + char.length);
    this.points = new Map(this.units.map((unit, point) => [unit, point]));
  }

  point(unit) {
    const found = this.points.get(unit);
    if (found === undefined) throw new Error(`Offset ${unit} cuts a character in two`);
    return found;
  }

  unit(point) {
    return this.units[point];
  }
}

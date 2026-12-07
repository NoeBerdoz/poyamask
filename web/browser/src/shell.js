// The thin shell around the student's ONNX graph: scripts/onnx/onnx_shell.py in JavaScript.
//
// Part of NoeBerdoz/tsm-machledata-anonymizer#148. It computes no layer. For one chunk of
// the engine (at most 384 words) it:
//
// 1. cuts the text to its first and last GLiNER2 word, as GLiNER2's long-text reader does;
// 2. adds a "." if the text does not end with ".", "!" or "?";
// 3. splits the words with GLiNER2's word pattern, lowercases them, keeps the first 384;
// 4. builds `( [P] entities ( [E] account_id … [E] username ) ) [SEP_TEXT] words`, each
//    piece tokenized on its own, without [CLS] or [SEP];
// 5. runs the graph: count_logits [1, 20] and span_logits [1, labels, words, 8];
// 6. if the count's argmax is 0 there is nothing; otherwise keeps every (label, start,
//    width) with sigmoid >= threshold that ends inside the text, and per label keeps spans
//    greedily by confidence without overlaps.
//
// Offsets are UTF-16 units. The ONNX Runtime module and the tokenizer are passed in, so
// the same code runs in Node (parity tests) and in the page's Web Worker.

import { W, caseless, ci, strip } from './pyre.js';
import { SPACE, WORD } from './unicode.js';

export const MAX_WORDS = 384;
export const MAX_WIDTH = 8;
// The engine's chunks (engine.py): 384 words, 64 of them shared with the previous chunk.
export const CHUNK_WORDS = 384;
export const CHUNK_OVERLAP = 64;
export const ENGINE_WORD = new RegExp(`${W}+|[^${WORD}${SPACE}]`, 'gu');

// GLiNER2 2.1.0's whitespace word splitter, with onnx_shell.py's re.IGNORECASE: URLs,
// e-mails, @names, words joined by - or _, then any other visible character.
const LETTER = ci('GLINER_LETTER');
export const GLINER_WORD = new RegExp(
  [
    `(?:${caseless('http')}${ci('LETTER_s')}?:\\/\\/${ci('GLINER_NOT_SPACE')}+` +
      `|${caseless('www')}\\.${ci('GLINER_NOT_SPACE')}+)`,
    `${ci('GLINER_LOCAL')}+@${ci('GLINER_DOMAIN')}+\\.${ci('GLINER_ALPHA')}{2,}`,
    `@${ci('GLINER_HANDLE')}+`,
    `${LETTER}+(?:${ci('GLINER_JOIN')}${LETTER}+)*`,
    ci('NOT_SPACE'),
  ].join('|'),
  'gu',
);

/** The graph inputs of one chunk. Offsets of the words are in `text`, the cut chunk. */
export class GraphInputs {
  constructor({ inputIds, wordPositions, schemaPositions, wordStarts, wordEnds, text, offset }) {
    Object.assign(this, { inputIds, wordPositions, schemaPositions, wordStarts, wordEnds });
    this.text = text;
    // Where `text` starts in the caller's chunk.
    this.offset = offset;
  }

  feeds(ort) {
    const tensor = (values) =>
      new ort.Tensor('int64', BigInt64Array.from(values, BigInt), [1, values.length]);
    return {
      input_ids: tensor(this.inputIds),
      attention_mask: tensor(this.inputIds.map(() => 1)),
      word_positions: tensor(this.wordPositions),
      schema_positions: tensor(this.schemaPositions),
    };
  }
}

/** Token ids of the prompt pieces, from the model's own tokenizer.json. */
export class Prompt {
  constructor(tokenizer, labels) {
    this.tokenizer = tokenizer;
    this.labels = [...labels];
    this.cache = new Map();
    const schema = ['(', '[P]', 'entities', '('];
    for (const label of this.labels) schema.push('[E]', label);
    schema.push(')', ')', '[SEP_TEXT]');
    this.prefix = [];
    this.schemaPositions = [];
    schema.forEach((piece, index) => {
      // [P] is piece 1, each [E] is piece 4, 6, 8, ...
      if (index === 1 || (index >= 4 && index % 2 === 0 && piece === '[E]')) {
        this.schemaPositions.push(this.prefix.length);
      }
      this.prefix.push(...this.ids(piece));
    });
  }

  ids(piece) {
    let ids = this.cache.get(piece);
    if (ids === undefined) {
      ids = Array.from(this.tokenizer.encode(piece, { add_special_tokens: false }).ids, Number);
      this.cache.set(piece, ids);
    }
    return ids;
  }

  /** The graph inputs for one engine chunk, or null when it has no word. */
  build(chunk) {
    const found = [...chunk.matchAll(GLINER_WORD)];
    if (found.length === 0) return null;
    const last = found.at(-1);
    const offset = found[0].index;
    let text = chunk.slice(offset, last.index + last[0].length);
    if (!/[.!?]$/.test(text)) text += '.';
    const words = [...text.matchAll(GLINER_WORD)].slice(0, MAX_WORDS);
    const inputIds = [...this.prefix];
    const wordPositions = [];
    for (const word of words) {
      // A word without sub-tokens points at the next token, as in GLiNER2.
      wordPositions.push(inputIds.length);
      inputIds.push(...this.ids(word[0].toLowerCase()));
    }
    return new GraphInputs({
      inputIds,
      wordPositions,
      schemaPositions: [...this.schemaPositions],
      wordStarts: words.map((word) => word.index),
      wordEnds: words.map((word) => word.index + word[0].length),
      text,
      offset,
    });
  }
}

/** numpy's float32(1 / (1 + exp(-float64(logit)))). */
const sigmoid = (logit) => Math.fround(1 / (1 + Math.exp(-logit)));

/** Labelled spans in the caller's chunk, sorted by position, as GLiNER2 returns them. */
export function decode(inputs, countLogits, spanLogits, labels, threshold, chunkLength) {
  let best = 0;
  for (let i = 1; i < countLogits.length; i += 1) if (countLogits[i] > countLogits[best]) best = i;
  if (best <= 0) return [];
  const words = inputs.wordStarts.length;
  const limit = Math.fround(threshold);
  const found = [];
  labels.forEach((label, index) => {
    const candidates = [];
    // Row-major order, as torch.where gives them: by start word, then width.
    for (let start = 0; start < words; start += 1) {
      for (let width = 0; width < MAX_WIDTH; width += 1) {
        const score = sigmoid(spanLogits[(index * words + start) * MAX_WIDTH + width]);
        if (!(score >= limit)) continue;
        const end = start + width + 1;
        if (end > words) continue;
        const first = inputs.wordStarts[start];
        const last = inputs.wordEnds[end - 1];
        if (!strip(inputs.text.slice(first, last))) continue;
        candidates.push({ score, first, last });
      }
    }
    const kept = [];
    // A stable sort keeps the row-major order between equal scores.
    candidates.sort((a, b) => b.score - a.score);
    for (const candidate of candidates) {
      if (kept.some((other) => candidate.first < other.last && other.first < candidate.last)) {
        continue;
      }
      kept.push(candidate);
    }
    for (const { score, first, last } of kept) {
      const start = first + inputs.offset;
      // The added "." can end one character past the chunk.
      const end = Math.min(last + inputs.offset, chunkLength);
      if (start < end) found.push({ start, end, label, score });
    }
  });
  return found.sort((a, b) => a.start - b.start || a.end - b.end);
}

/** [start, chunk text] of the engine's 384-word chunks, as engine._find cuts them. */
export function engineChunks(text) {
  const words = [...text.matchAll(ENGINE_WORD)];
  const chunks = [];
  for (let first = 0; first < words.length; first += CHUNK_WORDS - CHUNK_OVERLAP) {
    if (first && words.length - first <= CHUNK_OVERLAP) break;
    const part = words.slice(first, first + CHUNK_WORDS);
    const start = part[0].index;
    const last = part.at(-1);
    chunks.push([start, text.slice(start, last.index + last[0].length)]);
  }
  return chunks;
}

/** The student's ONNX graph with the shell around it. */
export class OnnxStudent {
  constructor(ort, session, tokenizer, labels, threshold) {
    this.ort = ort;
    this.session = session;
    this.prompt = new Prompt(tokenizer, labels);
    this.labels = [...labels];
    this.threshold = threshold;
  }

  /** [count logits, span logits] as Float32Arrays. */
  async run(inputs) {
    const outputs = await this.session.run(inputs.feeds(this.ort));
    const result = [outputs.count_logits.data, outputs.span_logits.data];
    for (const tensor of Object.values(outputs)) tensor.dispose?.();
    return result;
  }

  /** One engine chunk, like Gliner2Detector.detect on that chunk. */
  async predict(chunk) {
    const inputs = this.prompt.build(chunk);
    if (inputs === null) return [];
    const [count, spans] = await this.run(inputs);
    return decode(inputs, count, spans, this.labels, this.threshold, chunk.length);
  }

  /** A text of any length, chunk by chunk, like engine._find. */
  async find(text) {
    const spans = [];
    for (const [start, chunk] of engineChunks(text)) {
      for (const span of await this.predict(chunk)) {
        spans.push({ ...span, start: start + span.start, end: start + span.end });
      }
    }
    return spans;
  }
}

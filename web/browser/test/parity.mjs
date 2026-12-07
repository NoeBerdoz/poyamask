// Parity of the JavaScript shell, rules and masking with Python, in Node.
//
// Part of NoeBerdoz/tsm-machledata-anonymizer#148. It runs the same ONNX files with ONNX
// Runtime Web (WebAssembly) and compares, exactly, with what Python wrote:
//
// - step 2: token ids, gather positions, word offsets, count argmax and labelled spans of
//   each chunk, for the fp32 and the int8 file (scripts/onnx/browser_fixtures.py);
// - step 3: masked texts, mappings, masked spans and model calls, twice: with the spans of
//   the JavaScript shell, and with Python's own chunk spans replayed; then every mask(),
//   detect() and restore_parts() call of tests/test_engine.py and a corpus of unusual
//   characters (scripts/onnx/engine_cases.py).
//
// Offsets are compared in code points, as Python counts them. Scores are compared with a
// tolerance and reported: ONNX Runtime Web and native ONNX Runtime use other kernels.
//
// Usage (from web/browser):
//   node test/parity.mjs --models <folder with the .onnx files, tokenizer.json, labels.json>
//     [--t2-dev <t2-dev.jsonl> --t2-dev-fixtures <reference-t2-dev.json>]
//     [--out <results JSON>] [--threads 4]

import { readFileSync, writeFileSync } from 'node:fs';
import { join } from 'node:path';
import { parseArgs } from 'node:util';

import { PreTrainedTokenizer } from '@huggingface/transformers';
import * as ort from 'onnxruntime-web';

import * as engine from '../src/engine.js';
import { Offsets } from '../src/pyre.js';
import * as rules from '../src/rules.js';
import { ENGINE_WORD, GLINER_WORD, OnnxStudent, engineChunks } from '../src/shell.js';

const { values: args } = parseArgs({
  options: {
    models: { type: 'string' },
    't2-dev': { type: 'string' },
    't2-dev-fixtures': { type: 'string' },
    out: { type: 'string' },
    threads: { type: 'string', default: '4' },
    only: { type: 'string' },
  },
});
const here = new URL('..', import.meta.url).pathname;
const readJson = (path) => JSON.parse(readFileSync(path, 'utf-8'));
const same = (a, b) => JSON.stringify(a) === JSON.stringify(b);

const failures = [];
function check(ok, what, detail) {
  if (!ok) failures.push({ what, ...detail });
  return ok;
}

// ---------------------------------------------------------------- engine cases and corpus

function replayer(recorded, where) {
  const queue = [...recorded];
  return async (chunk) => {
    const next = queue.shift();
    if (!next || next.chunk !== chunk) {
      throw new Error(`${where}: the chunk differs from Python's`);
    }
    const offsets = new Offsets(chunk);
    return next.spans.map(([start, end, label]) => ({
      start: offsets.unit(start),
      end: offsets.unit(end),
      label,
    }));
  };
}

const maskedInPoints = (texts, masked) => ({
  texts: masked.texts,
  mapping: masked.mapping,
  spans: masked.spans.map((here_, t) => {
    const offsets = new Offsets(texts[t]);
    return here_.map((s) => [offsets.point(s.start), offsets.point(s.end), s.label, s.placeholder, s.by]);
  }),
  model_calls: masked.modelCalls,
  reserved: [...masked.reserved].sort(),
});

const pointSpans = (text, spans) => {
  const offsets = new Offsets(text);
  return spans.map((s) => [offsets.point(s.start), offsets.point(s.end), s.label]);
};

function pySorted(values) {
  // Python sorts strings by code point; ASCII placeholders sort the same in JavaScript.
  return [...values].sort();
}

async function engineCases(fixtures) {
  const summary = { mask: 0, detect: 0, restore: 0, skipped: 0, failed: 0 };
  check(same(engine.PLACEHOLDER_TYPES, fixtures.placeholder_types), 'PLACEHOLDER_TYPES', {});
  check(same(engine.RULE_LABELS, fixtures.rule_labels), 'RULE_LABELS', {});
  check(same(engine.MODEL_LABELS, fixtures.model_labels), 'MODEL_LABELS', {});
  for (const c of fixtures.cases) {
    if (c.skipped) {
      summary.skipped += 1;
      continue;
    }
    summary[c.kind] += 1;
    let ok;
    if (c.kind === 'restore') {
      const result = engine.restoreParts(c.response, c.mapping, c.sent);
      ok = check(same(result, [c.result.parts, c.result.unknown]), 'restore', { test: c.test });
    } else if (c.kind === 'detect') {
      const found = await engine.detect(c.texts[0], replayer(c.chunks, c.test));
      ok = check(same(pointSpans(c.texts[0], found), c.result), 'detect', { test: c.test });
    } else {
      const masked = await engine.mask(c.texts, {
        known: c.known,
        reserved: c.reserved,
        useModel: c.use_model,
        keepIssued: c.keep_issued,
        predict: replayer(c.chunks, c.test),
      });
      const mine = maskedInPoints(c.texts, masked);
      mine.reserved = pySorted(mine.reserved);
      ok = check(same(mine, c.result), 'mask', { test: c.test, mine, python: c.result });
    }
    if (!ok) summary.failed += 1;
  }

  const corpus = { texts: 0, failed: 0 };
  for (const row of fixtures.corpus) {
    corpus.texts += 1;
    const offsets = new Offsets(row.text);
    const pairs = (regex) =>
      [...row.text.matchAll(regex)].map((m) => [
        offsets.point(m.index),
        offsets.point(m.index + m[0].length),
      ]);
    let ruleSpans;
    try {
      ruleSpans = pointSpans(row.text, rules.findAll(row.text));
    } catch (error) {
      ruleSpans = { error: error.message };
    }
    const placeholderMatches = [...row.text.matchAll(engine.PLACEHOLDER_LIKE)];
    const mine = {
      rules: ruleSpans,
      engine_words: pairs(ENGINE_WORD),
      gliner_words: pairs(GLINER_WORD),
      placeholders: placeholderMatches.map((m) => [
        offsets.point(m.index),
        offsets.point(m.index + m[0].length),
      ]),
      token_ids: placeholderMatches.map((m) => engine.tokenId(m[0])),
    };
    const python = {
      rules: row.rules,
      engine_words: row.engine_words,
      gliner_words: row.gliner_words,
      placeholders: row.placeholders,
      token_ids: row.token_ids,
    };
    if (!check(same(mine, python), 'corpus', { text: row.text, mine, python })) corpus.failed += 1;
  }
  for (const row of fixtures.patterns) {
    const offsets = new Offsets(row.text);
    const mine = [...row.text.matchAll(engine.pattern(row.value))].map((m) => [
      offsets.point(m.index),
      offsets.point(m.index + m[0].length),
    ]);
    corpus.texts += 1;
    if (!check(same(mine, row.matches), 'pattern', { value: row.value, mine, python: row.matches })) {
      corpus.failed += 1;
    }
  }
  return { cases: summary, corpus };
}


// ---------------------------------------------------------------- the model and the shell

async function loadTokenizers(folder) {
  const json = readJson(join(folder, 'tokenizer.json'));
  const config = readJson(join(folder, 'tokenizer_config.json'));
  const { Tokenizer } = await import('@huggingface/tokenizers');
  return {
    transformers: new PreTrainedTokenizer(json, config),
    tokenizers: new Tokenizer(json, config),
  };
}

function compareText(record, text, student, python, stats, model) {
  const chunks = engineChunks(text);
  const textOffsets = new Offsets(text);
  const row = { text: record.name, chunks: chunks.length };
  row.chunks_equal = check(
    same(
      chunks.map(([start, chunk]) => [textOffsets.point(start), [...chunk].length]),
      record.chunks.map((c) => [c.start, c.length]),
    ),
    'chunks',
    { text: record.name, model },
  );
  row.ids_equal = true;
  row.positions_equal = true;
  row.words_equal = true;
  chunks.forEach(([, chunk], index) => {
    const reference = record.chunks[index];
    const inputs = student.prompt.build(chunk);
    if (!reference || (inputs === null) !== (reference.input_ids === undefined)) {
      row.ids_equal = check(false, 'empty chunk', { text: record.name, index });
      return;
    }
    if (inputs === null) return;
    const chunkOffsets = new Offsets(chunk);
    const wordOffsets = new Offsets(inputs.text);
    row.ids_equal &&= check(same(inputs.inputIds, reference.input_ids), 'input_ids', {
      text: record.name,
      index,
    });
    row.positions_equal &&= check(
      same(inputs.wordPositions, reference.word_positions) &&
        same(inputs.schemaPositions, reference.schema_positions),
      'positions',
      { text: record.name, index },
    );
    row.words_equal &&= check(
      same(inputs.wordStarts.map((u) => wordOffsets.point(u)), reference.word_starts) &&
        same(inputs.wordEnds.map((u) => wordOffsets.point(u)), reference.word_ends) &&
        chunkOffsets.point(inputs.offset) === reference.offset,
      'word offsets',
      { text: record.name, index },
    );
  });
  stats.chunks += chunks.length;
  return row;
}

async function compareModel(record, text, student, model, stats) {
  const python = record.models[model];
  const row = {};
  // Spans per chunk, with their scores.
  const chunks = engineChunks(text);
  let chunkSpansEqual = true;
  for (let i = 0; i < chunks.length; i += 1) {
    const [, chunk] = chunks[i];
    const inputs = student.prompt.build(chunk);
    const reference = python.chunks[i];
    if (inputs === null) continue;
    const [count, spanLogits] = await student.run(inputs);
    let best = 0;
    for (let k = 1; k < count.length; k += 1) if (count[k] > count[best]) best = k;
    check(best === reference.count_argmax, 'count argmax', { text: record.name, model, i });
    const { decode } = await import('../src/shell.js');
    const spans = decode(inputs, count, spanLogits, student.labels, student.threshold, chunk.length);
    const offsets = new Offsets(chunk);
    const mine = spans.map((s) => [offsets.point(s.start), offsets.point(s.end), s.label]);
    const theirs = reference.spans.map(([a, b, l]) => [a, b, l]);
    const keyOf = ([a, b, l]) => `${a}:${b}:${l}`;
    const pythonScores = new Map(reference.spans.map((s) => [keyOf(s), s[3]]));
    const jsScores = new Map(spans.map((s, k) => [keyOf(mine[k]), s.score]));
    for (const [k, score] of jsScores) {
      if (pythonScores.has(k)) {
        stats.scoreMaxAbs = Math.max(stats.scoreMaxAbs, Math.abs(score - pythonScores.get(k)));
      }
    }
    if (!same(mine, theirs)) {
      chunkSpansEqual = false;
      // Each difference with the probability of the side that keeps it. The other side's
      // probability is below the threshold, or its span lost to an overlapping one.
      const differences = [
        ...[...pythonScores].filter(([k]) => !jsScores.has(k)).map(([k, p]) => ({ span: k, side: 'python', p })),
        ...[...jsScores].filter(([k]) => !pythonScores.has(k)).map(([k, p]) => ({ span: k, side: 'js', p })),
      ].map((d) => ({ chunk: i, ...d, p: Number(d.p.toFixed(4)) }));
      stats.differences.push(...differences.map((d) => ({ text: record.name, ...d })));
      check(false, 'chunk spans', { text: record.name, model, i, differences });
    }
  }
  row.chunk_spans_equal = chunkSpansEqual;
  const found = await student.find(text);
  row.spans = found.length;
  row.spans_equal = check(
    same(pointSpans(text, found), python.spans.map(([a, b, l]) => [a, b, l])),
    'spans',
    { text: record.name, model },
  );
  stats.spans += found.length;

  const predict = engine.typed((chunk) => student.predict(chunk));
  const masked = maskedInPoints([text], await engine.mask([text], { predict }));
  const reference = {
    texts: [python.mask.text],
    mapping: python.mask.mapping,
    spans: [python.mask.spans],
    model_calls: python.mask.model_calls,
    reserved: python.mask.reserved,
  };
  masked.reserved = pySorted(masked.reserved);
  row.masked_text_equal = check(same(masked.texts, reference.texts), 'masked text', {
    text: record.name,
    model,
  });
  row.mask_equal = check(same(masked, reference), 'mask', { text: record.name, model });

  // Step 3 on its own: Python's chunk spans replayed through the JavaScript masking.
  const recorded = chunks.map(([, chunk], i) => ({
    chunk,
    spans: python.chunks[i].spans.map(([a, b, l]) => [a, b, engine.PLACEHOLDER_TYPES[l]]),
  }));
  const replayed = maskedInPoints(
    [text],
    await engine.mask([text], { predict: replayer(recorded, record.name) }),
  );
  replayed.reserved = pySorted(replayed.reserved);
  row.replayed_mask_equal = check(same(replayed, reference), 'replayed mask', {
    text: record.name,
    model,
  });
  return row;
}

async function runSet(name, payload, textOf, tokenizers, sessions, only) {
  const result = { texts: payload.texts.length, models: {} };
  const tokenizer = tokenizers.tokenizers;
  const labels = payload.prompts;
  // The tokenizer of transformers.js and the one it uses inside give the same ids.
  let tokenizerAgree = 0;
  let tokenizerPieces = 0;
  for (const record of payload.texts) {
    for (const word of textOf(record).toLowerCase().split(/\s+/u).filter(Boolean).slice(0, 50)) {
      tokenizerPieces += 1;
      const a = tokenizers.transformers.encode(word, { add_special_tokens: false });
      const b = Array.from(tokenizer.encode(word, { add_special_tokens: false }).ids, Number);
      if (same(a.map(Number), b)) tokenizerAgree += 1;
    }
  }
  result.transformers_tokenizer_agrees = `${tokenizerAgree}/${tokenizerPieces}`;
  check(tokenizerAgree === tokenizerPieces, 'transformers tokenizer', { set: name });

  for (const [model, session] of Object.entries(sessions)) {
    if (only && model !== only) continue;
    const student = new OnnxStudent(ort, session, tokenizer, labels, payload.threshold);
    const stats = { chunks: 0, spans: 0, scoreMaxAbs: 0, differences: [] };
    const rows = [];
    for (const record of payload.texts) {
      const text = textOf(record);
      const row = compareText(record, text, student, null, stats, model);
      Object.assign(row, await compareModel(record, text, student, model, stats));
      if (record.parity25 !== undefined) row.parity25 = record.parity25;
      rows.push(row);
    }
    const count = (field, subset = rows) => `${subset.filter((r) => r[field]).length}/${subset.length}`;
    const fields = [
      'chunks_equal',
      'ids_equal',
      'positions_equal',
      'words_equal',
      'chunk_spans_equal',
      'spans_equal',
      'masked_text_equal',
      'mask_equal',
      'replayed_mask_equal',
    ];
    const summary = {
      chunks: stats.chunks,
      spans: stats.spans,
      score_max_abs_common_spans: stats.scoreMaxAbs,
      span_differences: stats.differences.length,
      differences_within_0_05_of_threshold: stats.differences.filter(
        (d) => Math.abs(d.p - payload.threshold) <= 0.05,
      ).length,
    };
    for (const field of fields) summary[field] = count(field);
    if (rows.some((r) => r.parity25 !== undefined)) {
      const subset = rows.filter((r) => r.parity25);
      summary.parity25_subset = Object.fromEntries(fields.map((f) => [f, count(f, subset)]));
    }
    summary.rows = rows;
    summary.differences = stats.differences;
    result.models[model] = summary;
    console.log(name, model, JSON.stringify({ ...summary, rows: undefined, differences: undefined }));
  }
  return result;
}

async function main() {
  const fixtures = join(here, 'fixtures');
  const report = { onnxruntime_web: ort.env.versions?.web ?? null };
  report.engine = await engineCases(readJson(join(fixtures, 'engine-cases.json')));
  console.log('engine cases', JSON.stringify(report.engine));

  if (args.models) {
    ort.env.wasm.numThreads = Number(args.threads);
    const sessions = {};
    for (const model of ['fp32', 'int8']) {
      if (args.only && args.only !== model) continue;
      const file = readFileSync(join(args.models, `student-${model}.onnx`));
      sessions[model] = await ort.InferenceSession.create(file, {
        executionProviders: ['wasm'],
        graphOptimizationLevel: 'all',
      });
    }
    const tokenizers = await loadTokenizers(args.models);
    const invented = readJson(join(fixtures, 'reference-invented.json'));
    report.invented = await runSet('invented', invented, (r) => r.text, tokenizers, sessions, args.only);
    if (args['t2-dev'] && args['t2-dev-fixtures']) {
      const texts = new Map(
        readFileSync(args['t2-dev'], 'utf-8')
          .split('\n')
          .filter(Boolean)
          .map((line) => JSON.parse(line))
          .map((row) => [row.id, row.text]),
      );
      const payload = readJson(args['t2-dev-fixtures']);
      report.t2_dev = await runSet('t2-dev', payload, (r) => texts.get(r.name), tokenizers, sessions, args.only);
    }
  }
  report.failures = failures.length;
  report.first_failures = failures.slice(0, 20);
  if (args.out) writeFileSync(args.out, `${JSON.stringify(report, null, 1)}\n`);
  console.log(`failures: ${failures.length}`);
  for (const failure of failures.slice(0, 10)) console.log(JSON.stringify(failure).slice(0, 800));
  process.exitCode = failures.length ? 1 : 0;
}

await main();

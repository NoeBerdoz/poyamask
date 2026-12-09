// The masking of the browser (web/browser/src/engine.js) against Python's, without a browser
// and without the model: node --test web/test/engine.test.mjs
//
// engine-cases.json holds every mask() and restore_parts() call of tests/test_engine.py with
// what Python returned (scripts/onnx/engine_cases.py). Each call is replayed here with the
// same model answers and must give the same masked texts, mapping and spans. The parity check
// of web/browser/test/parity.mjs does the same and more, but needs the npm packages.
// Every name in the texts is invented.
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { test } from 'node:test';

import * as engine from '../browser/src/engine.js';
import { Offsets } from '../browser/src/pyre.js';

const fixtures = JSON.parse(
  readFileSync(new URL('../browser/fixtures/engine-cases.json', import.meta.url), 'utf8'),
);

/** A model that answers each chunk as Python's fake model did. */
function replayer(recorded) {
  const queue = [...recorded];
  return async (chunk) => {
    const next = queue.shift();
    assert.equal(next?.chunk, chunk, 'the chunk differs from Python');
    const offsets = new Offsets(chunk);
    return next.spans.map(([start, end, label]) => ({ start: offsets.unit(start), end: offsets.unit(end), label }));
  };
}

/** A model that finds each [label, value] where the value is written exactly so. */
const finds = (...pairs) => async (chunk) =>
  pairs.flatMap(([label, value]) => {
    const start = chunk.indexOf(value);
    return start < 0 ? [] : [{ start, end: start + value.length, label }];
  });

test('every mask() call of the Python tests gives the same result', async () => {
  const cases = fixtures.cases.filter((c) => c.kind === 'mask' && !c.skipped);
  assert.ok(cases.length > 70);
  for (const c of cases) {
    const masked = await engine.mask(c.texts, {
      known: c.known,
      reserved: c.reserved,
      useModel: c.use_model,
      keepIssued: c.keep_issued,
      predict: replayer(c.chunks),
    });
    const spans = masked.spans.map((here, t) => {
      const offsets = new Offsets(c.texts[t]);
      return here.map((s) => [offsets.point(s.start), offsets.point(s.end), s.label, s.placeholder, s.by]);
    });
    assert.deepEqual(
      { texts: masked.texts, mapping: masked.mapping, spans, reserved: [...masked.reserved].sort() },
      { texts: c.result.texts, mapping: c.result.mapping, spans: c.result.spans, reserved: c.result.reserved },
      c.test,
    );
    // The same order of keys as Python's dict.
    assert.deepEqual(Object.keys(masked.mapping), Object.keys(c.result.mapping), c.test);
  }
});

test('the Python tests of a value split over two lines are among the replayed calls', () => {
  // A parametrized test is recorded as name[parameters].
  const names = new Set(
    fixtures.cases.filter((c) => c.kind === 'mask' && !c.skipped).map((c) => c.test.split('[')[0]),
  );
  for (const name of [
    'test_value_broken_over_two_lines_is_one_value',
    'test_any_white_space_inside_a_value_gives_one_placeholder',
    'test_different_names_and_cases_keep_their_own_placeholders',
    'test_a_split_value_keeps_the_placeholder_of_an_earlier_message',
    'test_an_earlier_split_value_is_one_value_with_the_one_line_form',
    'test_a_password_keeps_its_exact_spaces',
    'test_a_decomposed_accent_is_the_same_value',
    'test_a_mapping_of_an_earlier_version_keeps_each_spelling_and_picks_the_first',
    'test_a_value_of_an_earlier_message_is_found_with_a_decomposed_accent_or_a_hyphen',
  ]) {
    assert.ok(names.has(name), `${name} is not in engine-cases.json: run scripts/onnx/engine_cases.py`);
  }
});

test('a name split over two lines and on one line is one placeholder', async () => {
  const masked = await engine.mask(['Zoé\nMorand écrit. Zoé Morand répond.', 'Signé Zoé \tMorand'], {
    predict: finds(['PERSON', 'Zoé\nMorand'], ['PERSON', 'Zoé Morand']),
  });
  assert.deepEqual(masked.texts, ['<PERSON_1> écrit. <PERSON_1> répond.', 'Signé <PERSON_1>']);
  assert.deepEqual(masked.mapping, { '<PERSON_1>': 'Zoé Morand' });
  assert.deepEqual(engine.restore('Bonjour <PERSON_1>.', masked.mapping, masked.texts), ['Bonjour Zoé Morand.', []]);
});

test('other names and another case keep their own placeholders', async () => {
  const masked = await engine.mask(['Zoé\nMorand, Zoé Moran, ZOÉ  MORAND.'], {
    predict: finds(['PERSON', 'Zoé\nMorand'], ['PERSON', 'Zoé Moran'], ['PERSON', 'ZOÉ  MORAND']),
  });
  assert.deepEqual(masked.texts, ['<PERSON_1>, <PERSON_2>, <PERSON_3>.']);
  assert.deepEqual(masked.mapping, {
    '<PERSON_1>': 'Zoé Morand',
    '<PERSON_2>': 'Zoé Moran',
    '<PERSON_3>': 'ZOÉ MORAND',
  });
});

test('a later message keeps the placeholder of a split name', async () => {
  const first = await engine.mask(['Lettre de Zoé\nMorand'], { predict: finds(['PERSON', 'Zoé\nMorand']) });
  const second = await engine.mask(['Et Zoé Morand ?'], {
    known: first.mapping,
    reserved: [...first.reserved],
    predict: finds(['PERSON', 'Zoé Morand']),
  });
  assert.deepEqual(second.texts, ['Et <PERSON_1> ?']);
  assert.deepEqual(second.mapping, { '<PERSON_1>': 'Zoé Morand' });
});

test('a password keeps its exact spaces', async () => {
  const masked = await engine.mask(['Ancien: maple  fern. Nouveau: maple fern.'], {
    predict: finds(['SECRET', 'maple  fern'], ['SECRET', 'maple fern']),
  });
  assert.deepEqual(masked.texts, ['Ancien: <SECRET_1>. Nouveau: <SECRET_2>.']);
  assert.deepEqual(masked.mapping, { '<SECRET_1>': 'maple  fern', '<SECRET_2>': 'maple fern' });
  assert.deepEqual(engine.restore('<SECRET_1> puis <SECRET_2>', masked.mapping, masked.texts), [
    'maple  fern puis maple fern',
    [],
  ]);
});

test('a mapping of an earlier version keeps each spelling and picks the first for a new one', async () => {
  const known = { '<PERSON_1>': 'Zoé\nMorand', '<PERSON_2>': 'Zoé Morand' };
  const masked = await engine.mask(['Zoé\nMorand', 'Zoé Morand', 'Zoé\tMorand'], {
    known,
    reserved: ['PERSON_2'],
    useModel: false,
  });
  assert.deepEqual(masked.texts, ['<PERSON_1>', '<PERSON_2>', '<PERSON_1>']);
  assert.deepEqual(masked.mapping, known);
});

test('a value of an earlier message is found with a decomposed accent or a hyphen', async () => {
  const known = { '<PERSON_1>': 'Zoé Morand' };
  const masked = await engine.mask(['De Zoé Morand, de Zoé Mo-\nrand et de Zoé Mor­and.'], {
    known,
    useModel: false,
  });
  assert.deepEqual(masked.texts, ['De <PERSON_1>, de <PERSON_2> et de <PERSON_3>.']);
  // The value of the same text is searched as before (detect(), the benchmarks' path).
  const found = await engine.detect('Zoé Morand, Zoé Mo-\nrand', finds(['PERSON', 'Zoé Morand']));
  assert.deepEqual(found.map((s) => [s.start, s.end]), [[0, 10]]);
});

test('sameValue composes accents, joins each run of white space into one space and keeps the case', () => {
  assert.equal(engine.sameValue('Zoé Morand'), 'Zoé Morand');
  assert.equal(engine.sameValue(' Zoé\r\n Morand\t'), 'Zoé Morand');
  assert.equal(engine.sameValue('ZOÉ MORAND'), 'ZOÉ MORAND');
  assert.equal(engine.sameValue('Jean-Luc'), 'Jean-Luc');
});

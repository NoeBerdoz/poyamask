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
    'test_a_mapping_of_an_earlier_version_keeps_each_spelling_and_picks_the_first',
  ]) {
    assert.ok(names.has(name), `${name} is not in engine-cases.json: run scripts/onnx/engine_cases.py`);
  }
});

test('a known value is found where Python finds it, in any Unicode form', () => {
  // engine_cases.py records engine._search_value: the search of a value in an NFC copy of
  // the text, with offsets mapped back to the text (issue #197).
  assert.ok(fixtures.patterns.some((row) => row.value === 'Té'));
  for (const row of fixtures.patterns) {
    const offsets = new Offsets(row.text);
    const mine = engine
      .searchValue(row.value, row.text)
      .map(([start, end]) => [offsets.point(start), offsets.point(end)]);
    assert.deepEqual(mine, row.matches, `${row.value} in ${JSON.stringify(row.text)}`);
  }
});

test('the Python tests of a known value in another form are among the replayed calls', () => {
  const names = new Set(
    fixtures.cases.filter((c) => c.kind === 'mask' && !c.skipped).map((c) => c.test.split('[')[0]),
  );
  for (const name of [
    'test_a_known_value_is_found_in_another_form',
    'test_a_known_value_is_found_in_a_canonically_equivalent_form',
    'test_marks_in_another_order_are_another_letter',
    'test_a_value_first_found_broken_over_two_lines_is_found_joined',
    'test_a_value_found_in_one_text_is_found_decomposed_in_another',
    'test_the_end_of_an_ordinary_word_is_never_masked',
    'test_a_two_letter_value_is_still_found_alone',
    'test_an_ordinary_word_that_holds_a_known_value_stays_whole',
    'test_a_known_value_next_to_punctuation_or_in_another_case',
    'test_a_value_of_one_letter_in_another_form_is_not_searched',
    'test_the_signs_next_to_a_known_value_stay_outside_it',
    'test_a_known_value_is_found_in_its_case_that_nfc_would_change',
    'test_a_value_never_ends_inside_the_marks_of_a_letter',
    'test_a_value_that_ends_with_a_mark_is_found_alone',
  ]) {
    assert.ok(names.has(name), `${name} is not in engine-cases.json: run scripts/onnx/engine_cases.py`);
  }
});

test('côté stays whole in both spellings with Té known, and the offsets are in the text', async () => {
  const known = { '<PERSON_1>': 'Té' };
  for (const text of ['c\u00f4t\u00e9', 'co\u0302te\u0301']) {
    assert.deepEqual((await engine.mask([text], { known, useModel: false })).texts, [text]);
  }
  const text = '🙂 Zoe\u0301 Mo-\nrand';
  const masked = await engine.mask([text], { known: { '<PERSON_1>': 'Zoé Morand' }, useModel: false });
  assert.deepEqual(masked.texts, ['🙂 <PERSON_1>']);
  const [span] = masked.spans[0];
  assert.equal(text.slice(span.start, span.end), 'Zoe\u0301 Mo-\nrand');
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

test('sameValue joins each run of white space into one space and keeps the case', () => {
  assert.equal(engine.sameValue(' Zoé\r\n Morand\t'), 'Zoé Morand');
  assert.equal(engine.sameValue('ZOÉ MORAND'), 'ZOÉ MORAND');
  assert.equal(engine.sameValue('Jean-Luc'), 'Jean-Luc');
});

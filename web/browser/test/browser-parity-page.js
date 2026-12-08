// The page of the browser parity check (browser-parity.mjs), run by headless Chrome.
//
// Part of NoeBerdoz/poyamask#148. It loads the archive's files with ONNX Runtime Web, as the
// hosted worker does (WebAssembly, graph optimization "all"), cuts each text into the
// engine's chunks and posts the labelled spans of every chunk, with their scores and code
// point offsets, to the local server. It posts no text. A failure posts only the fixed name
// of the stage and, while a text runs, that text's ID: never an exception message, which
// could quote a T2-dev text.
import { Tokenizer } from '/node_modules/@huggingface/tokenizers/dist/tokenizers.min.mjs';
import * as ort from '/node_modules/onnxruntime-web/dist/ort.wasm.min.mjs';

import { Offsets } from '/src/pyre.js';
import { OnnxStudent, engineChunks } from '/src/shell.js';

const post = (path, body) =>
  fetch(path, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });

// Where the page is, for the failure report: a fixed stage name and a text ID.
const where = { stage: 'load', id: null };

async function run() {
  const json = async (path) => (await fetch(path)).json();
  const [reference, labels, tokenizerJson, tokenizerConfig] = await Promise.all([
    json('/reference.json'),
    json('/model/labels.json'),
    json('/model/tokenizer.json'),
    json('/model/tokenizer_config.json'),
  ]);
  const model = new Uint8Array(await (await fetch('/model/model.onnx')).arrayBuffer());
  ort.env.wasm.wasmPaths = new URL('/node_modules/onnxruntime-web/dist/', location.href).href;
  ort.env.wasm.numThreads = reference.threads;
  const session = await ort.InferenceSession.create(model, {
    executionProviders: ['wasm'],
    graphOptimizationLevel: 'all',
  });
  where.stage = 'session';
  const student = new OnnxStudent(ort, session, new Tokenizer(tokenizerJson, tokenizerConfig), labels, reference.threshold);
  const results = [];
  where.stage = 'predict';
  for (const { id, text } of reference.texts) {
    where.id = id;
    const textOffsets = new Offsets(text);
    const chunks = [];
    for (const [start, chunk] of engineChunks(text)) {
      const offsets = new Offsets(chunk);
      const spans = (await student.predict(chunk)).map((s) => [
        offsets.point(s.start),
        offsets.point(s.end),
        s.label,
        s.score,
      ]);
      chunks.push({ start: textOffsets.point(start), length: [...chunk].length, spans });
    }
    results.push({ id, chunks });
  }
  where.stage = 'report';
  where.id = null;
  await post('/result', {
    ort: ort.env.versions?.web ?? null,
    threads: ort.env.wasm.numThreads,
    crossOriginIsolated: self.crossOriginIsolated,
    results,
  });
}

run().catch(() => post('/error', { stage: where.stage, id: where.id }));

// ONNX Runtime imports this factory through env.wasm.wasmPaths.mjs. Keep the
// module it uses so we can read its linear memory without creating a second one.
import createModule from '../node_modules/onnxruntime-web/dist/ort-wasm-simd-threaded.mjs';

let runtime;

export default async function createRuntime(options) {
  runtime = await createModule(options);
  return runtime;
}

export function wasmBytes() {
  // Emscripten replaces the heap view when memory grows. Read the current one
  // and count the buffer shared by the inference threads only once.
  return runtime?.HEAPU8?.buffer.byteLength ?? null;
}

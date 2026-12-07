// From the registry to the app, for the MLOps workflow slide and the appendix. docs/model-registry.md:113-153.
export const DELIVERY_STEPS = [
  // docs/model-registry.md:121-127: the backend checks versions in descending order and needs a
  // gate PASS for the same archive SHA-256 as the published version.
  { title: 'Backend checks', line: 'only a version with a PASS for the same file hash' },
  // docs/model-registry.md:129-132: download_url valid for 15 minutes, exact object generation.
  { title: 'Signed link', line: 'valid 15 minutes, for that exact file' },
  // docs/model-registry.md:138-141: the app checks size and SHA-256 and that the model loads.
  { title: 'App checks', line: 'size, SHA-256, and that the model loads' },
  // docs/model-registry.md:145-150: installs and records version, hash, gate run.
  { title: 'Installed', line: 'version, hash and gate run on record' },
]
// docs/model-registry.md:149-153 and issue #67 comment, scenario 4 (run 47675775444): the download
// of v2 failed on purpose and the app kept pii-student-demo v1.
export const KEEPS_LAST_GOOD = { kept: 'v1', failed: 'v2', run: '47675775444' }

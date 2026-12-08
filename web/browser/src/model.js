// The approved model files and their SHA-256, built into the page.
//
// Part of NoeBerdoz/poyamask#148. The page refuses any file whose SHA-256
// differs from the value here, downloaded or already stored in the browser.

import { APPROVED } from './approved.js';

export const THRESHOLD = 0.4;

export const MODELS = {
  int8: {
    name: 'Student, int8 (prototype)',
    files: {
      model: {
        path: 'models/student-int8.onnx',
        bytes: 140263386,
        sha256: 'cf2c7bcb03e154d1ec9214359f0bee2f29e2174770bd96da691ac5add4c8c152',
      },
      tokenizer: {
        path: 'models/tokenizer.json',
        bytes: 5196244,
        sha256: '718909348cb46b92c96a16b891ae827c6cbe7f16fec04c280ca82910f48e735f',
      },
      tokenizerConfig: {
        path: 'models/tokenizer_config.json',
        bytes: 711,
        sha256: '233beed1f1095cccfc7907cde31a8d90a0c6aa4fdfaf6493f8e55fd162e81ae6',
      },
      labels: {
        path: 'models/labels.json',
        bytes: 419,
        sha256: '54c1110de2e3f7bf742c56ddc2dd48c164595cf8dee375c6a9f109e7c3ec3ebe',
      },
    },
  },
  fp32: {
    name: 'Student, fp32 (timing only)',
    files: {
      model: {
        path: 'models/student-fp32.onnx',
        bytes: 541166056,
        sha256: 'faf215a2b5ba92eaf759dc41b78213d9748de705596f6f3b2bdf839dddae74d4',
      },
    },
  },
};
// fp32 shares the tokenizer and labels of int8.
MODELS.fp32.files = { ...MODELS.int8.files, ...MODELS.fp32.files };

// The approved archive (src/approved.js). Its digest also namespaces the Hosting URLs.
export const APPROVED_ARCHIVE_SHA256 = APPROVED.archiveSha256;
const archivePath = `models/${APPROVED_ARCHIVE_SHA256}`;
MODELS.approved = {
  name: 'Student, weight-only int8',
  files: {
    model: { ...APPROVED.files.model, path: `${archivePath}/model.onnx` },
    tokenizer: { ...APPROVED.files.tokenizer, path: `${archivePath}/tokenizer.json` },
    tokenizerConfig: { ...APPROVED.files.tokenizerConfig, path: `${archivePath}/tokenizer_config.json` },
    labels: { ...APPROVED.files.labels, path: `${archivePath}/labels.json` },
  },
};

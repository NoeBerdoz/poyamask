// The approved browser model: the archive's SHA-256 and the SHA-256 of each file the page loads.
//
// Part of NoeBerdoz/poyamask#148. The committed values name the archive that passed the
// browser-equivalence check of 7 December 2026. The deploy job of demo-publish.yml replaces
// this file in the hosted copy with the values of the version it publishes in pii-student-web
// (web/stage-hosting.mjs), so the page always checks the files of the deployed version.

export const APPROVED = {
  archiveSha256: '154bdcf565b789c20eeccd44d79f2b756e38de03c04793eb643f5214106215a9',
  files: {
    model: { bytes: 149531372, sha256: '1100610cd08048a9fd861ee962a054e8646fae7e4d246111b58990a8cba97d7c' },
    tokenizer: { bytes: 5196244, sha256: '718909348cb46b92c96a16b891ae827c6cbe7f16fec04c280ca82910f48e735f' },
    tokenizerConfig: { bytes: 711, sha256: '233beed1f1095cccfc7907cde31a8d90a0c6aa4fdfaf6493f8e55fd162e81ae6' },
    labels: { bytes: 419, sha256: '54c1110de2e3f7bf742c56ddc2dd48c164595cf8dee375c6a9f109e7c3ec3ebe' },
  },
};

// The failure messages of the browser parity check. Part of NoeBerdoz/poyamask#148.
//
// A failure of the page names a fixed stage and, during the texts, a text ID that the
// reference holds. Nothing the page sends is printed as it is: an exception message
// raised while a T2-dev text runs could quote that text, and Actions logs are public.

export class ParityError extends Error {}

export const PAGE_STAGES = ['load', 'session', 'predict', 'report'];

/** The fixed message for a page failure report. */
export function pageFailure(body, knownIds) {
  const stage = PAGE_STAGES.includes(body?.stage) ? body.stage : 'unknown stage';
  const id = typeof body?.id === 'string' && knownIds.has(body.id) ? ` on text ${body.id}` : '';
  return `The page failed at ${stage}${id}.`;
}

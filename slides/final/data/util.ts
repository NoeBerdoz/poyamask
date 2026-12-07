// Small helpers for the numbers of the deck. Every number itself lives in the data files
// next to this one, each with a comment naming its source file and line.

export type Count = { n: number; of: number }

/** 954 of 1,080 as "954/1,080" */
export const fmtCount = (c: Count) => `${c.n.toLocaleString('en-US')}/${c.of.toLocaleString('en-US')}`

/** an exact share as a percentage with one decimal, for display only (decisions use counts) */
export const pct = (c: Count, digits = 1) => `${((100 * c.n) / c.of).toFixed(digits)} %`

/** bytes to megabytes (10^6), one decimal, as the docs write sizes */
export const mb = (bytes: number, digits = 1) => (bytes / 1e6).toFixed(digits)

/** how many times smaller than a reference size, two decimals */
export const times = (ref: number, bytes: number, digits = 2) => (ref / bytes).toFixed(digits)

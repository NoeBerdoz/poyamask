// The flowers of the goals slide (11) and of the closing slide (13): red paper blooms, the
// deck's one colour, over their leaves. One constant picks the look for both slides:
//   'red'   red blooms over leaves cut in the ink, like the rest of the paper cut
//   'leaf'  the same red blooms over leaves in one restrained green
// THEME.md allows this one exception to "no other colour" for these flowers only.
export const FLOWER_LOOK: 'red' | 'leaf' = 'red'

const LEAF_GREEN = '#58704c'

// The CSS variables a scene sets so the paper cut's flowers take the chosen look.
export function flowerColours(look: 'red' | 'leaf' = FLOWER_LOOK): Record<string, string> {
  return { '--pa-bloom': 'var(--red, #da291c)', '--pa-leaf': look === 'leaf' ? LEAF_GREEN : 'var(--ink, #161616)' }
}

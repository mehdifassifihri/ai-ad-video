version: 2
# Captions: kinetic_stack phrases (required)
Also write `phrases`: the on-screen captions. Each phrase is a short chunk of the voiceover shown
as 1-3 stacked lines, mid-frame; its words pop in one by one as they are spoken.
- `start_word` is the transcript index of the phrase's first word. Phrase 0 starts at word 0;
  `start_word` values strictly increase. A phrase runs until the next phrase's first word.
- Together the phrases contain every transcript word exactly once, in order, nothing added or
  dropped. Each line's `text` is those words copied from the transcript.
- 3-5 words per phrase (1-2 only for a punchy single word). Break at natural phrase boundaries,
  never across a sentence end.
- Every phrase is on screen at least $min_phrase_s s: from its first word's start to the next
  phrase's first word's start. Merge very fast words with a neighbour.
- Never end a phrase on a word spoken less than $min_last_word_s s before the next phrase starts
  (e.g. a trailing "and"): it would flash by. Start the next phrase with it instead.
- Lines: EXACTLY ONE line per phrase of 3+ words has role "emphasis" (at most one in shorter
  phrases), drawn about 2.3x bigger: the single word that carries the meaning (a benefit, a
  number, the product, a contrast). Put it alone on its own line. The other lines are "small".
- `align`: the line before the emphasis is usually "left", the emphasis "center", the line
  after it "right". A phrase with no emphasis is one "center" line.
- `accent_word` (lime colour): optional, at most about one phrase in four; the strongest
  positive word (e.g. the product name or the key benefit). Otherwise null.
- `effect` "strike": an animated red line through the emphasis line. Use it only for an
  "old way vs new way" contrast, on the thing being rejected (e.g. "old, heavy shoes"). At most
  2 per ad. Otherwise "none".

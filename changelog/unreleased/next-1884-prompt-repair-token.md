bump: patch
ship: yes
kind: fixed

A prompt repair is no longer dropped when its text is only part of a longer word or tag already in the prompt (issue #1884). On the negative side a tag counts as already there only when that whole tag is present, ignoring letter case, so a short tag inside a longer one is still added. On the prompt side a line counts only when its words are already there as whole words, so a word inside a longer word does not hide the repair. A line or tag that really is already there is still left as it stands, added once.

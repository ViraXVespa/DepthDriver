bump: patch
ship: no

The fingerprint-records numbering test plans a synthetic move
instead of a real one (issue #2238). The test built its fixture
from a landed move's real record filenames, coupling it to that
move's landing: when the move takes its number, the files it
names are renamed away, and the drift check names the coupling.
The fixture now uses invented stems and asserts the same thing
— a three-file move behind a standing chain of 75 takes the
next number, its companions sharing it.

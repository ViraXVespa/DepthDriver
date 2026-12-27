bump: patch
kind: fixed
ship: yes

- The film leg's treatment decode stands cured, DD #2899: `treat_clip`'s frame decode in `depthdriver/imaging/treat.py` named the frame-sync option's old spelling, gone from ffmpeg 8 on, so under the standing ffmpeg the decode died before a frame was read and `treat_clip` failed on every clip. The decode now names `-fps_mode passthrough`, in the form DD #2838 landed for the clip family, and keeps ffmpeg's own last word — a source that stands on disk but will not decode raises `cannot decode <file>: <the decode's ground>`, never as frames that simply are not there. A test in `tests/unit/test_treatments.py` pins the undecodable source's form (a wreck that probes as a clip and loses its payload).

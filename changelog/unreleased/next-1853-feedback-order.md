bump: patch
ship: yes
kind: fixed

The studio's feedback list keeps reports filed in the same minute in a stable newest-first order (issue #1853). Each report stores its own precise filing time, and the list sorts on that instead of the file's write time, which often ties. The minute shown on the page is unchanged.

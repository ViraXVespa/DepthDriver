bump: patch
ship: yes

Package ops: the host file's [ops] allow now keys by package and op ("pkg:op", the package's distribution name and the op id), the shape the docs have always shown. A package no entry names is not imported at all. Before this change, any non-empty allow imported every installed depthdriver.ops package and only filtered the ops it offered afterwards, so allowing one trusted op ran import-time code from every installed package — the opposite of what the docs promise. An allow entry without the "pkg:op" shape is noted as naming no package, and a package that was loaded but contributed no allowed op is noted too.

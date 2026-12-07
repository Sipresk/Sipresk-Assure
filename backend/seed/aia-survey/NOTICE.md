# AIA questionnaire files

`<version>/survey-enfr.json` is the questionnaire of the official Algorithmic Impact Assessment tool,
one file per tool version, taken from the git history of https://github.com/canada-ca/aia-eia-js
(MIT licence, (c) 2019 Government of Canada). `manifest.json` lists the commit of each version.
The files were exported by the aia-prefill-canada project (see ../official/aia-corpus/NOTICE.md);
we checked that `v1.0.1` and `v0.10.0` are byte-identical to the tool's own repository.

The platform uses them to read the answer codes in AIA exports and to recompute the impact level
the same way the tool does (src/store.ts, calculateFinalScore).

MIT License. Copyright (c) 2019 Government of Canada - Gouvernement du Canada. Permission is hereby
granted, free of charge, to any person obtaining a copy of this software and associated
documentation files, to deal in the Software without restriction, subject to the following
condition: the above copyright notice and this permission notice shall be included in all copies
or substantial portions of the Software. THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY
KIND.

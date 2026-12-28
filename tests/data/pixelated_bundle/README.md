# Sanitized Pixelated adapter fixture

This directory contains minimal, synthetic-shaped v1 and v2 exports that follow
the real Pixelated Studio Edition research-bundle filenames and columns. They
are software-test inputs, not experimental results. Identifiers are deliberately
anonymous and no URL, credential, device identity or personal path is retained.

`context.json` and `context-v2.json` are intentionally separate from their
bundle directories: Pixelated cannot declare the complete comparison context
required by the research contract, so callers must provide it explicitly.

`producer-sampled-v2.tar` and `producer-sampled-v2-source.json` are retained
artificial producer-export fixtures, no longer used by any active test. Their
bytes are bound by a historical N11 source receipt, so do not remove or
regenerate them. The original N11 reproduction helper and test can be found
at the archived study revision; they are not part of the current passive
diagnostic workflow.

The v1 `valid/` bundle and `context.json` remain intentionally in the tree for
the explicit legacy-format rejection regression; the v2 bundle and context
remain the active synthetic adapter-test inputs.

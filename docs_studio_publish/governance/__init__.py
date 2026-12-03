"""The governance index writer and the board's sign-off register.

Moved here from terrane-governance by the governance repository's decision
0003, which keeps this toolchain and retires that one. The modules are
terrane-governance's own, unchanged, so the index this toolchain writes and
the approval digest it verifies a sign-off against are the ones terrane and
existing sign-offs already rely on: `yamlish`, `lifecycle`, `config` and
`content` read the repository; `index` writes `governance-index/1`;
`singlesource` resolves a record's text for its approval digest; `signoffs`
records, revokes and verifies a board's decisions; `findings`,
`fingerprint` and `register` are what those need. `board` is the one entry
point the rest of the toolchain uses.
"""

from .. import __version__  # noqa: F401  (register.py reads the package version)

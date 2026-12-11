# IBM Plex Sans Arabic, Medium, Arabic subset

The Arabic-script fallback for the candidate's name, which renders in IBM Plex Serif (no Arabic glyphs).
Loaded by `next/font/local` in `src/app/layout.tsx`, scoped by `unicode-range` to the Arabic blocks and
ZWNJ, so Latin text never uses it and the browser downloads it only for a name that has Arabic script.

- File: `IBMPlexSansArabic-Medium-arabic.woff2` (SHA-256 `90aef64fea9794f232332e907d45810ab268d1a11721340025eba2a2cdb36d5c`), weight 500, Google Fonts' `arabic` subset of IBM Plex Sans
  Arabic, version v15, unmodified and not renamed (the same files `next/font/google` self-hosts for the
  other Plex families). Self-hosted: no font service is contacted at build or at run time.
- License: SIL Open Font License 1.1, Copyright © 2017 IBM Corp., Reserved Font Name "Plex"
  ([LICENSE.txt](LICENSE.txt)). A modified or re-subset file must not keep the name "Plex".

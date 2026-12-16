# Data License

The vocabulary data in `engine/data/` (including `raw/`, `bundles/`, 
`overrides.json` and `vocab.json`), and puzzle files generated from it, 
are licensed under **Creative Commons Attribution-ShareAlike 4.0 
International (CC BY-SA 4.0)**.

- License deed: https://creativecommons.org/licenses/by-sa/4.0/
- Legal code: https://creativecommons.org/licenses/by-sa/4.0/legalcode

The source code in this repository is licensed separately under the MIT
license (see `LICENSE.txt`). The MIT license does not apply to the data.

## Sources

This data is adapted from the following works:

1. **JLPT vocabulary lists** by Jonathan Waller, licensed under Creative
   Commons BY (credit required).
   Lists: https://www.tanos.co.uk/jlpt/
   License statement: https://www.tanos.co.uk/jlpt/sharing/
   (archived: https://web.archive.org/web/20260927074436/https://www.tanos.co.uk/jlpt/sharing/)
   CC BY deed: https://creativecommons.org/licenses/by/4.0/

2. **yomitan-jlpt-vocab** by Stephen Kraus (stephenmk), licensed under
   CC BY-SA 4.0. Files `original_data/n5.csv`, `n4.csv` and `n3.csv` were taken
   from commit `b062d4e38c4bdd0950ae1d4ec55f04b176182e03` (2025-08-26).
   https://github.com/stephenmk/yomitan-jlpt-vocab

3. **JMdict**, by the Electronic Dictionary Research and Development Group
   (EDRDG), licensed under CC BY-SA 4.0. The yomitan-jlpt-vocab lists include
   JMdict entry IDs and spelling choices derived from JMdict. This
   publication has included material from the JMdict (EDICT, etc.) dictionary
   files in accordance with the licence provisions of the EDRDG.
   https://www.edrdg.org/wiki/index.php/JMdict-EDICT_Dictionary_Project
   Licence: https://www.edrdg.org/edrdg/licence.html

## Changes made

The data was modified from the original files:

- From `n5.csv`, `n4.csv` and `n3.csv` the columns `kana` (used as the puzzle
  answer) and `waller_definition` (used as the clue) were extracted. The other
  columns were dropped, and each entry was tagged with the level of the file it
  came from.
- Entries were filtered to answers of 2 or more characters made up only of
  hiragana (U+3041 to U+3096). Entries containing any other character,
  including katakana and the long vowel mark ー, were removed. Answers that
  start with a small kana or end with っ were also removed.
- Text was NFC-normalized.
- Only one entry per answer was kept. The files were read in the order n5, n4,
  n3, and the first usable entry for each answer was kept; later entries with
  the same answer were removed.
- Entries whose definition was empty or a placeholder were skipped, unless a
  hand-written clue was supplied for them (see below).
- Clues were rewritten from the definitions: split at commas and rejoined,
  numbered sense markers such as "(1)" removed, and all words lowercased except
  for a short list of proper nouns (such as days of the week and Japanese).
- Some clues were replaced by hand-written ones in `engine/data/overrides.json`
  where the original was truncated, did not match the reading, or was
  malformed. These are original wording, written with reference to the source
  definitions, and are covered by the same license as the rest of the data.

See `engine/scripts/clean_vocab.py`, `engine/scripts/clean_clue.py` and
`engine/src/kana.py` for the exact rules.

## Attribution requirements for apps

Any app or site built from this data must credit the sources above and link to
the licenses, on a screen reachable from a menu (for example "About" or
"Sources"), not only on a start-up screen. Copyright in the underlying
dictionary material remains with its original holders; do not claim copyright
over it.

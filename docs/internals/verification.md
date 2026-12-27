# How this repository is verified

`task ci` is the full gate suite (see `CONTRIBUTING.md`). This page says what it does not cover here, and how
to check that part.

## Converting decks with LibreOffice

The tests that convert a deck for real (pictures of pages, `compare`, the preview's drawing) skip when
LibreOffice is not installed, and GitHub Actions does not install it. Run `task ci` on a machine that has
LibreOffice before a pull request, so those tests run too.

## Telling a refactor from a change

Two more checks are run by hand before a pull request, because they answer what the tests cannot:

- `task snapshot:check` bakes the made-up project under `tests/corpus/` and compares every page's XML with what is kept in `tests/corpus/snapshot/`. A refactor leaves it identical, to the byte. A change that is meant to move a page is followed by `task snapshot`, and the pages it moved show in the pull request's diff.
- `task mutate -- tests/mutants/_example.toml` breaks the code the ways a table lists and expects the tests to go red each time. A mutant that stays green is something no test is watching; write the table for what you changed next to that one.

A new page type, part or look goes into the corpus in the same pull request — `tests/layout/test_corpus.py` stays red until it does.

## Where a test's promise is written

Each folder of tests has a `contracts.txt`: one row for each promise, with the test file that guards it. `task lint:test-contracts` checks that every test file is in a row and that every row names files that exist.

- A new test file comes with its row.
- Say the promise in what can be seen from outside: what a deck looks like, what is refused, what a command prints or writes.
- Before removing a test, look for the red it has seen (`tests/mutants/` and the history). A test that stopped a real defect keeps its row.

`task test:changed` runs the tests of the packages a change touches (`.tooling/repo/test-select.txt`). It can miss a break in another package; `task ci` runs every test.

## Keeping private decks out of a push

Test with made-up decks. Text copied out of a real document is stopped machine-wide at push time by the guard every repository on the maintainer's machine goes through, so this repository carries no check of its own.

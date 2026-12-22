# Contributing

Bug reports, translations, corrections, examples and features are all welcome.

## Report a bug

Open an [issue](https://github.com/Jeffrey-Automations/AutoControlGUI/issues) that says:

1. which versions of Python and AutoControl you use,
2. which operating system and processor,
3. what you did,
4. what you expected,
5. what happened instead.

`je_auto_control failure-bundle bug.zip --error "what happened"` collects most of this, with secrets removed. Look
through the file before you attach it: it contains a picture of your screen unless you add `--no-screenshot`.

Do not open an issue for a security problem. Report it privately, as [SECURITY.md](SECURITY.md) describes.

## Suggest a feature

Open an issue that says what you would like to do, why, and how it should work.

## Change something

1. Fork the repository and clone your fork.
2. Set up as in [Development](docs/guides/en/development.md), which also has the rules CI checks.
3. Keep the change to one thing, and make sure it works on Windows, macOS and Linux.
4. Add a test for what you changed, and run the tests that belong to it.
5. Update the documents that describe it: the three READMEs, the guides and the manual say the same.
6. Open a pull request that says what the change does and why.

A pull request that only corrects spelling, comments, logging or formatting needs no test. Reviews usually happen at
the weekend, once CI has passed.

Everybody is expected to follow the [code of conduct](CODE_OF_CONDUCT.md).

# Release and Maintenance Guide

## Current package version

The package metadata currently declares version `0.1.0` in `pyproject.toml`. Keep the package version, Git tag, and changelog entry aligned.

## Before preparing a release

From a clean checkout:

1. Use Python 3.10 or newer.
2. Create and activate a virtual environment.
3. Install development dependencies:
   ```bash
   python -m pip install -e ".[dev]"
   ```
4. Run the test suite:
   ```bash
   python -m pytest
   ```
5. Build and validate distributions:
   ```bash
   python -m pip install --upgrade build twine
   python -m build
   python -m twine check dist/*
   ```
6. Test the built wheel in a clean environment:
   ```bash
   python -m venv .venv-package-check
   # macOS/Linux
   .venv-package-check/bin/python -m pip install dist/*.whl
   .venv-package-check/bin/pulsepipe --help
   # Windows PowerShell: activate the environment, then install the wheel
   ```
7. Review the GitHub Actions CI and security workflows for the exact commit intended for release.
8. Update `CHANGELOG.md` with verified changes and the release date.

The CI workflow runs the test matrix and package build/metadata/install checks. The security workflow runs dependency and static-analysis checks. A successful workflow is evidence for that commit and those checks; it is not a guarantee that the software is defect-free or secure in every deployment.

## Tagging a release

After review, create an annotated tag matching the package version:

```bash
git tag -a v0.1.0 -m "PulsePipe 0.1.0"
git push origin v0.1.0
```

For a later release, update the version in `pyproject.toml`, add a corresponding changelog section, and use the matching tag. Do not reuse an existing version tag.

## Publishing

This guide does not publish to PyPI or any package registry. Publishing is intentionally a separate owner-controlled decision. Before publishing, review package metadata, repository ownership, license choice, distribution contents, and whether the release is intended to be public.

## License and distribution rights

No license has been selected. Do not describe the project as open source or grant redistribution rights unless the owner deliberately adds an appropriate license or signs a separate agreement. Evaluation or portfolio review alone does not change ownership.

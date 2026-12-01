# Drop downloaded characters here

One folder per character: `assets/incoming/<short_name>/` containing the download (zip is fine) and a
`source.yaml` with url, author and licence. Then run:

    .venv/bin/python -m orchestrator.main check-character --all

Full guide: `docs/CHARACTER_INTAKE.md`. Contents of this folder (except this README) are git-ignored.

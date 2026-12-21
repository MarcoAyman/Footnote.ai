# Snapshot files

`make export` writes the results files here (`results/latest.json`, `results/providers.json`, `results/repro.json`,
`results/dev_arms.json`) from the run files in `docs/results/`: numbers, settings and run ids only. The other JSON
files are placeholders (`"placeholder": true`, no numbers, empty lists); the console shows "—" for every value a
file does not carry.

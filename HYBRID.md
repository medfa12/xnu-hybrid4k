# xnu-hybrid4k

Build harness for a VMAPPLE xnu kernel with a **4 KiB hardware translation
granule and 16 KiB VM pages** (`PAGE_RATIO == 4`). Hosts without a 16 KiB
stage-1 granule, such as Snapdragon X2 under WHPX, can then walk guest tables
natively, while macOS userland and kexts keep 16 KiB pages.

- `build.sh`, `patches/`, `templates/`: [blacktop/darwin-xnu-build](https://github.com/blacktop/darwin-xnu-build)
  at `6639065` (MIT, see `LICENSE`), unmodified.
- `hybrid-patches/`: the hybrid granule patch series against xnu-12377.121.6
  (macOS 26.5).
- `.github/workflows/kernel.yml`: builds the `stock` and `hybrid` variants on
  `macos-26` and uploads only the open-source kernel and build logs.

Only open-source xnu is built here. No Apple binaries are committed or uploaded.

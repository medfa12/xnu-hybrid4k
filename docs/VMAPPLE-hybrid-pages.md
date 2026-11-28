# VMAPPLE hybrid page patch

The working tree at `ac9718f` targets arm64e macOS VMAPPLE DEVELOPMENT and RELEASE. Stage-1 translation uses a 4 KiB granule for both TTBRs. The VM allocates 16 KiB frames and pmap represents each ordinary VM mapping with four adjacent hardware leaves. The build keeps the large-memory macOS link address and VA width.

**Verification status.** Header checks passed for both configurations. Isolated native ARM64 tests exercised the actual cold mapper and selected static-mapping and pmap functions. A linked XNU kernel and a guest boot are still unverified.

## Geometry and layout

| Quantity | Result |
| --- | --- |
| `ARM_PGSHIFT`, `ARM_PGBYTES` | 12, 4096 |
| Private `PAGE_SHIFT`, `PAGE_SIZE` | 14, 16384 |
| `PAGE_RATIO`, `TEST_PAGE_RATIO_4`, `PT_INDEX_MAX` | 4, true, 4 |
| `TCR_EL1_BOOT.TG0`, `.TG1` | 0b00, 0b10. Both encode 4 KiB |
| `T0SZ_BOOT`, `T1SZ_BOOT` and the two encoded TCR fields | 17, 17. Each TTBR covers 47 VA bits |
| `native_pt_attr`, `pta_root_level` | `pmap_pt_attr_4k`, level 0. The source initializer computes `(17 - 16) / 9` |
| `ARM_TT_ROOT_SHIFT`, L1, L2, L3 shifts | 39, 30, 21, 12 |
| Coverage per L0, L1, L2, L3 entry | 512 GiB, 1 GiB, 2 MiB, 4 KiB |
| TTBR root | 256 usable descriptors, 2048 bytes. Each cold root occupies a full 4096-byte page. The user-root allocator can pack 2 KiB roots |
| Full child table and contiguous PTE hint | 512 descriptors per table. A hint covers 16 leaves or 64 KiB |
| `ARM_LARGE_MEMORY`, `__ARM_MIXED_PAGE_SIZE__` | 1, undefined |
| Kernel link address and indices | `0xfffffe0007004000` from `makedefs/MakeInc.def`. Root index 252, L1 index 0 |
| `VM_MIN_KERNEL_ADDRESS`, `KERNEL_PMAP_HEAP_RANGE_START`, `VM_MAX_KERNEL_ADDRESS` | `0xfffffe0000000000`, `0xfffffe1000000000`, `0xfffffecfffffffff` |
| Kernel-private `MACH_VM_MAX_ADDRESS` | `0x00007ffffe000000` |
| `CPUWINDOWS_TOP - CPUWINDOWS_BASE` | 2 MiB for 128 VM-page slots |
| `BOOTSTRAP_TABLE_SIZE`, `ROPAGETABLE_SIZE` | 8,445,952 and 8,417,280 bytes |

The fixed link address, heap offset, user VA width and ordinary 16 KiB VM page interfaces preserve the corresponding stock ABI assumptions. The existing runtime pmap walker masks the VA to the configured width before indexing a level. The cold walker does the same explicitly, so the TTBR1 sign extension cannot select an entry in the unused upper half of the L0 page. The DroidVM true-4K port provided a comparison for boot and pmap assumptions. Its board-specific build and loader changes are outside this VMAPPLE patch.

## Files changed

| File | Reason |
| --- | --- |
| [pexpert/pexpert/arm64/VMAPPLE.h](pexpert/pexpert/arm64/VMAPPLE.h) | Existing worktree change, retained. Selects the hybrid board flag and removes the native 16 KiB and mixed-size flags. |
| [osfmk/mach/arm/vm_param.h](osfmk/mach/arm/vm_param.h) | Existing worktree change, retained. Kernel-private PAGE_SHIFT is the compile-time PAGE_MAX_SHIFT. Public consumers continue to use the exported VM page-size interface. |
| [osfmk/arm64/proc_reg.h](osfmk/arm64/proc_reg.h) | Sets TnSZ and root geometry. A TTBR1 root uses `VA[46:39]`, while a child L1 uses all of `VA[38:30]`. Hardware size, TG fields, descriptor counts, address masks and contiguous hints take their existing 4 KiB selections. |
| [osfmk/arm64/start.s](osfmk/arm64/start.s) | Builds both early trees within a bounded pool, with 2 MiB blocks and 4 KiB edge leaves. Preserves the old reachable prefix at the KC and checks VA/PA block congruence. Aligns the warm transition and makes an oversized transition an assembler error. |
| [osfmk/arm/data.s](osfmk/arm/data.s) | Reserves the hybrid read-only translation-table pool in the integrity-protected const section. |
| [osfmk/arm64/genassym.c](osfmk/arm64/genassym.c) | Exports the cold and read-only pool sizes from the C definitions to assembly. |
| [osfmk/arm64/arm_vm_init.c](osfmk/arm64/arm_vm_init.c) | Builds and walks an L0-rooted static pmap, including low globals, early allocations, the high window and the replacement identity map. Keeps the aperture in its stock 64 GiB band and aligns its slide with the physical block offset. Preserves neighboring mappings during offline block splitting. Places the KC tables used during sealing in a complete 2 MiB block and bounds the RO allocator. |
| [osfmk/arm/arm_init.c](osfmk/arm/arm_init.c) | Sets the runtime PAGE_SHIFT_CONST to 14 even on small-memory guests, before the VM page constants are initialized. |
| [osfmk/arm/pmap/pmap.h](osfmk/arm/pmap/pmap.h) | Sizes both bootstrap pools for the new depth and coverage. Expresses the macOS heap offset as 64 GiB independently of the translation granule. |
| [osfmk/arm/pmap/pmap.c](osfmk/arm/pmap/pmap.c) | Checks actual root and PTD geometry, validates mapping-group alignment, maintains group wiring and ref/mod state, and checks the hardware L3 boundary on removal. Preserves the low-globals alias and installs its four read-only leaves. Uses an L2 commpage subtree with an aligned randomized PFZ group, proves the reservation bounds and invalidates the subtree range on removal. |
| [osfmk/arm/pmap/pmap_data.c](osfmk/arm/pmap/pmap_data.c) | Computes the initial descriptor budget from the number of leaf tables needed to cover RAM, rounded up, and enables the constant VM-page PV-batch fit assertion. A PTD can describe four tables sharing a frame. The larger bootstrap reserve is conservative. |
| [osfmk/arm/cpu_data_internal.h](osfmk/arm/cpu_data_internal.h) | Sizes 32 CPUs × 4 copy slots in the same 16 KiB units used by the slot indexer. |
| [osfmk/arm64/machine_routines.c](osfmk/arm64/machine_routines.c) | ml_static_protect uses the L0-aware walker. It prechecks all four leaves for validity and contiguous-hint restrictions, preserves their individual PAs and flushes successful pages. A store barrier precedes TLBI. Lengths above the 32-bit range-flush API use a full flush. |
| [osfmk/arm64/loose_ends.c](osfmk/arm64/loose_ends.c) | Bounds apply_func_phys by the remainder of the managed 16 KiB physical frame. Checks the length by subtraction to avoid wrapping the end address. |
| [osfmk/arm64/lowmem_vectors.c](osfmk/arm64/lowmem_vectors.c) | Publishes the VM shift of 14 in the initial debugger low globals, consistent with the later page-info update. |
| [osfmk/kdp/ml/arm/kdp_vm.c](osfmk/kdp/ml/arm/kdp_vm.c) | Uses the hardware offset mask for five debugger copy-length calculations. Subtracting a 16 KiB VM-page offset from 4096 could underflow. |
| [osfmk/vm/vm_compressor_algorithms.c](osfmk/vm/vm_compressor_algorithms.c) | Selects the 16 KiB WKdm format for both directions of VM-page compression. |
| [osfmk/vm/vm_kern.c](osfmk/vm/vm_kern.c) | Proves the kernel-map upper bound can be rounded up by the maximum VM page mask, which is 0x3fff here. |
| [san/memory/kasan-arm64.c](san/memory/kasan-arm64.c) | Descends the extra root level for optional KASAN shadow installation and lookup. Uses KASAN's early physical-address conversion before the permanent map is active. |

This report, `VMAPPLE-hybrid-pages.md`, is the additional working-tree file. The generated test objects and executable harness were removed. Windows denied removal and enumeration of `.hybrid-verify-svw2kx04`, a scratch directory created by the first harness attempt. Git may print a permission warning for that directory.

## Reviewed assertions, pool limits and invalidation

- The original full-L1 allocation assertion in `pmap.c` becomes a half-page L0 assertion for hybrid. The actual pmap root allocator independently derives the same size from the VA mask and native root level. A separate assertion requires both the four-leaf ratio and four PTD slots.
- Commpage insertion shares an L2 entry covering 2 MiB. The 32-bit subtree must start at or above `VM_MAX_ADDRESS`. The entire 64-bit subtree must fit in the reserved `_COMM_PAGE64_NESTING_START/SIZE` interval and contain both data pages. The four fixed 32-bit and 64-bit page addresses must satisfy 16 KiB alignment. PFZ text stays in that subtree and cannot overlap either data group. Both mixed-only `#error` checks remain in place.
- Each cold root can need three L1 tables, 1025 L2 tables and two L3 tables for an arbitrarily placed, at-most-1-TiB RAM interval. Including both roots gives 2062 hardware pages. The cold allocator checks the end before each child allocation. A cold-boot geometry failure spins while the MMU is off. The RO pool budgets for the aperture, the identity leaf table and two permanent roots, up to one block of alignment padding, and a full 512-table block for the KC. The allocator panics on exhaustion.
- The physical aperture preserves the stock 64 GiB placement bands. Within the 1 GiB slide range, its base has the same offset modulo 2 MiB as the first PA. That preserves L2 block alignment and leaves up to 512 candidate slide positions. Static and bootstrap table pages are individually 4 KiB aligned. VM-owned frames and ordinary group mappings are 16 KiB aligned.
- `flush_mmu_tlb_region_asid_async` takes bytes and derives the number of hardware pages from `pt_attr_leaf_shift`. A single 16 KiB mapping produces four 4 KiB operands in the by-VA fallback. With range TLBI enabled, the existing encoder uses the 4 KiB TG, SCALE 0 and NUM 1 for this request. Removing a shared commpage L2 now invalidates its entire 2 MiB range, including RO data and PFZ text. These are source checks of the invalidate operands. Runtime SMP ordering requires a guest.

## Verification performed

1. Used MSYS2 Clang with `-target arm64e-apple-macos -ffreestanding -DXNU_KERNEL_PRIVATE=1 -DKERNEL_PRIVATE=1 -DKERNEL=1 -DARM64_BOARD_CONFIG_VMAPPLE=1 -DARM_LARGE_MEMORY=1 -DXNU_PLATFORM_MacOSX=1 -DXNU_TARGET_OS_OSX=1` and the checkout's `osfmk`, `pexpert`, `bsd`, `libkern` and `EXTERNAL_HEADERS` include roots. Ran 32 constant-expression checks and the source commpage assertions with each of `-DDEVELOPMENT=1` and `-DRELEASE=1`. The harness included the actual `mach/arm/vm_param.h` and its board/register headers and extracted the dependent pmap, commpage and window definitions from the tree. This covered the values above. The native attribute object and level calculation were also inspected directly.
2. Assembled the hybrid cold mapper and the cold handoff for arm64e Mach-O. Emitted a warm-transition Mach-O object using the source PAC, register-write and MOV64 macros and an empty stand-in for the missing platform `APPLY_TUNABLES` macro. Inserting an extra 4096 bytes caused the one-page assembler bound to reject the warm transition.
3. Executed the mapper instructions on Windows ARM64 with an ABI wrapper and an in-memory table pool. For each case, traversed **all populated descriptors in both trees** and checked leaf type, attributes, exact VA-to-PA coverage, absence of adjacent mappings and the untouched end sentinel. The table counts below include both roots.

   | Mapped bytes in each tree | Table pages used by both | Case |
   | --- | ---: | --- |
   | `0x4000` | 8 | Four leaves at the stock kernel link VA |
   | `0x2234000` | 10 | Partial edges and interior 2 MiB blocks |
   | `0x4028000` | 12 | Cross a 1 GiB boundary |
   | `0x600000` | 14 | Cross a 512 GiB L0 boundary |
   | `0xffffff8000` | 2062 | Misaligned almost-1-TiB interval, using the exact reserved capacity |
   | `0xffffffc000` | 2056 | Aligned start and partial final block near 1 TiB |

4. Ran source-extracted static walker, page-protection and grouped-PTE routines with a host allocator, identity PA conversion and instrumented flushes. Checked initialization across L0 and L1 boundaries, all 512 descriptors after splitting a block, preservation of a live 64 KiB hint group, and four consecutive output PAs followed by a group clear. `ml_static_protect` updated four leaves and requested a 16 KiB flush. A conflicting hint and a bad fourth leaf both failed without partially modifying that VM page. These tests exercised ordinary ARM64 instructions. System registers, real MMU walks, CTRR, PAC hypercalls and TLB shootdowns require the guest.
5. Ran `git diff --check`. Compared the full-tree literal search with the tracked-source search and checked that every matching file and line is classified once below.

## Outstanding, ordered by likely boot impact

1. **Build and link.** Neither DEVELOPMENT nor RELEASE has been through the Apple build, linker or kernel collection tools. Generated headers, platform tunables, the macOS SDK and the matching KDK/KC are needed to validate the complete translation units and linked image. The extra cold and RO pools occupy about 16.1 MiB combined. Their linked section placement and the final contents of the single warm-transition page need verification.
2. **Cold handoff.** A real VMAPPLE boot must confirm the supplied physical memory interval, KC header location, boot-argument accessibility, VA/PA congruence modulo 2 MiB and the first TCR/TTBR writes. The pool is dimensioned for up to 1 TiB. A loader using firmware also needs the host to handle the firmware's earlier granule. Host and firmware integration were outside this working tree.
3. **Permanent mapping and lockdown.** Boot with the matching fileset, AuxKC, trust data, RAM size and slide. Inspect the aperture edges and verify that the KC tables fit the 512-table static budget and that sealing `__DATA_CONST` succeeds under PV-CTRR. The reserve covers at most 512 distinct 4 KiB KC table allocations after aperture setup. The actual mix of segment boundaries and forced L3 mappings determines that count.
4. **Secondary CPUs and VM activity.** Exercise warm reset on a second CPU, ASID switches, shared-cache nesting, the PFZ mapping, all CPU copy windows, faults, wiring, pageout and concurrent removal. The isolated tests cannot establish TLB coherency or group-update behavior under SMP.
5. **Binary and device compatibility.** Ordinary arm64 tasks still request a 16 KiB VM map. Removing mixed-size support also compiles out the explicit force-4-KiB software-page spawn path in `bsd/kern/mach_loader.c`. Software relying on that facility, including Rosetta configurations, needs separate compatibility testing. No prebuilt kext, userland, storage or display workload was run. Optional KASAN received the root-walker change and has not been booted.

## Full-tree site classification

The inventory covers every matching **line** in the patched source, including comments, closing preprocessor directives, tests and inactive implementations. Line numbers are relative to this working tree. The case-sensitive substring expression was `__ARM_16K_PG__|ARM_PGSHIFT|ARM_PGBYTES|TEST_PAGE_RATIO_4|PAGE_RATIO|ARM_TT_ROOT|T1SZ_BOOT`. `git grep -n -I -E` and a separate ripgrep scan agreed on **276 lines across 32 files**. The generated report and verification scratch are excluded. The changed-file table records replacements whose final lines contain none of the search terms, including the VM-map round-up check, PTD budget and physical callback limit.

### `osfmk/arm/arm_init.c`

- `444` — Legacy small-memory selection. Hybrid initializes the exported VM shift to 14 before this fallback.

### `osfmk/arm/cpu_data_internal.h`

- `72` — Legacy CPU-window upper bound. Hybrid uses the VM slot stride of 16 KiB with a compile-time bounds check.

### `osfmk/arm/machine_routines.h`

- `1318` — PAC pointer stripping derives significant address bits from the TTBR1 width, which stays 47 bits.

### `osfmk/arm/pmap/pmap.c`

- `116`, `121`, `122`, `124` — Root allocation and build-time invariants. The hybrid L0 has 256 descriptors. The legacy full-L1 assertion applies to other full-root builds.
- `278` — Commpage nesting level for the 4 KiB attribute set. L2 selects a shared 2 MiB region in this layout.
- `321`, `323`, `325` — Native attribute selection takes the 4 KiB branch. The 16 KiB attribute object is not the native pmap.
- `419`, `422`, `853`, `2279`, `12979` — Hardware exports, root bounds and VA width. Values are level 0, 256 entries, 4096-byte hardware pages and 47 significant VA bits.
- `586`, `681`, `687` — Grouped software wiring and common PTE writer. A valid group shares attributes and advances its output address in 4 KiB increments. Empty and compressed values repeat.
- `1352` — Low-globals debugger ABI. Select the historical 16 KiB-aligned alias.
- `1658`, `2429`, `2480`, `2481` — PPL permission updates and KC lockdown. VMAPPLE has no PPL.
- `3996` — Table teardown diagnostics count compressed markers on the leading leaf of each group.
- `4173`, `4204`, `4433`, `4506` — Removal. Check one hardware table end, remove one VM page per iteration, enforce group alignment, and use the group size for the preemption threshold.
- `5022`, `5247`, `5526`, `5542`, `5717`, `5728` — Physical and virtual protection paths. Account, stride, bound and invalidate a complete four-leaf mapping.
- `5908`, `5933`, `6224`, `6271`, `6376`, `6546`, `6638`, `6809` — Entry, replacement and wiring. Take the exclusive pmap lock for a multi-leaf commit, validate group alignment, replace all four leaves and account one VM page.
- `7408`, `7425`, `7506` — Reference/modify clearing. Advance from one leading PTE to the next and charge the preemption threshold per VM page.
- `8094`, `8254`, `8535`, `8603` — Fast-fault forcing and resolution. Compute one group for accounting and TLBI, and round the fault VA to the leading leaf.
- `10307`, `10342` — Shared-region unnest. Change global attributes by group and advance the VA by 16 KiB.
- `10821`, `11316` — Physical-page TLB and cache-attribute maintenance. Flush the full mapped size at each VA.
- `11503` — PFZ randomization. Choose one of the 128 aligned candidate groups and retry collisions with data or RO data.
- `11583`, `11608` — Commpage reservation assertions. Apply the 32-bit exclusion and 64-bit reserved-region proof to hybrid. The legacy L1-above-user-max comparison belongs to the narrower VA configuration.
- `11635`, `11638`, `11733`, `11736` — Mixed-only insertion/removal checks. The enclosing mixed-size condition is false, so the unsupported native/mixed combination still produces a build error on configurations which select it.
- `14960` — pmap test logic recognizes the emulated 16 KiB VM mapping size.

### `osfmk/arm/pmap/pmap.h`

- `120`, `121` — Hybrid bootstrap and read-only pool sizes, measured in actual translation pages.
- `127`, `129` — Legacy boot budgets for other large-memory and small-memory geometries.
- `274`, `275` — Software-to-hardware ratio and grouped writer predicate. Both are constant in this build.
- `283`, `284` — Explicit hardware page-number conversions. A VM ppnum uses the separate VM shift.
- `824`, `830` — PPL and guarded I/O-filter stack reservations, including their hardware guard pages. Outside VMAPPLE.

### `osfmk/arm/pmap/pmap_data.c`

- `195` — Compile-time fit check for a batch of reverse mappings in one VM page.
- `3976`, `3993`, `4015`, `4034` — PPL stack mappings and guard pages. Outside VMAPPLE.
- `4070`, `4084`, `4100`, `4117` — Guarded I/O-filter stack mappings and guard pages. Outside VMAPPLE.

### `osfmk/arm/pmap/pmap_data.h`

- `814`, `815`, `817`, `820`, `821` — PTD slot selection. The active 4 KiB native branch gives four table slots per managed VM frame. Mixed, native 16 KiB and unsupported alternatives retain their own conditions.

### `osfmk/arm64/arm_vm_init.c`

- `63`, `674`, `689`, `822` — Kernel-protect and monitor-only exception alias layout, table allocation and copying. These paths are gated out on VMAPPLE.
- `86`, `129` — Bootstrap storage is hardware-aligned. The published TTBR1 size is 17.
- `480`, `485`, `510`, `1863`, `2018`, `2025`, `2206`, `2324`, `2380`, `2440` — Allocate and clear hardware-sized tables, including the L0 children, invalid and kernel roots, low globals, optional CTRR test table, early kernel VA and high windows.
- `588`, `631`, `632` — Debug VA walk and hardware-page counts. Skip missing L0 entries before accessing their L1 children.
- `910`, `922`, `931`, `934` — Warm TTBR0 replacement. Clear the hardware root and child tables while constructing the one-leaf identity mapping.
- `1088`, `1092`, `1106`, `1110` — Protection builder. Preserve neighboring block mappings when splitting, initialize an empty table when appropriate, and cover the rounded VM range using 4 KiB leaves.
- `1762`, `1767`, `1772`, `1778`, `1783`, `1788` — PPL-only removal of early KC aliases, one hardware mapping at a time.
- `1909` — Boot memory accounting. Truncate managed RAM to the 16 KiB VM boundary.
- `2004` — Other builds compare their boot table page count with capacity in pages. Hybrid checks capacity as it allocates in assembly.
- `2329`, `2333` — PPL and I/O-filter stack setup, outside VMAPPLE.

### `osfmk/arm64/genassym.c`

- `306`, `307` — Export the hardware size and shift to assembly as PGBYTES and PGSHIFT. TTBR1 starts at the next 4 KiB page.

### `osfmk/arm64/locore.s`

- `149` — Expected-fault PC comparison uses the TTBR1-derived VA mask.

### `osfmk/arm64/lowmem_vectors.c`

- `87` — Legacy initializer. Hybrid publishes the VM shift at initialization, matching the later low-globals patch.

### `osfmk/arm64/machine_routines.c`

- `2022` — PPL-only assertion excluding ratio four. VMAPPLE selects the non-monitor path.
- `2044`, `2055` — Validate every leaf in a software page before applying permissions, then update only the permission bits in each descriptor.

### `osfmk/arm64/platform_tests.c`

- `2079` — Test fault address derived from the kernel VA width.

### `osfmk/arm64/proc_reg.h`

- `332`, `333` — Kernel-protect address-layout documentation.
- `952`, `989` — TG0/TG1 encodings. Both take their hardware 4 KiB alternatives.
- `1088`, `1094`, `1100` — Alternative T0SZ geometry below the explicit hybrid case. Hybrid sets 17.
- `1108`, `1109`, `1111`, `1113`, `1115`, `1117`, `1119`, `1121`, `1123` — Independent T1SZ options and the shared-TnSZ fallback. VMAPPLE uses T1SZ equal to T0SZ. The independent hybrid case also specifies 17.
- `1163`, `1164`, `1169`, `1170`, `1172`, `1176`, `1180`, `1181` — TCR register templates for kernel-protect, SPTM, normal boot and explicit per-granule attributes. The normal VMAPPLE boot template uses the selected TG and T0SZ and T1SZ values of 17.
- `1852`, `1853`, `1855`, `1857`, `1858` — Native hardware shift, byte size and offset mask select 12, 4096 and 4095.
- `1918`, `1921` — Optional 42-bit-PA concatenated stage-2 L1 index. Independent of the new stage-1 L0.
- `1990`, `2016`, `2042` — Hardware level sizes, shifts and masks select the existing 4 KiB descriptor geometry.
- `2048`, `2063`, `2064`, `2065`, `2066`, `2068`, `2069`, `2070`, `2071` — Root description and aliases. Hybrid uses L0. Other native configurations use L1. The TTBR root index is shortened by TnSZ on access.
- `2154`, `2188`, `2300`, `2352`, `2399` — Hardware TTE count, block address fields, leaf address fields, PTE count and contiguous hint geometry, respectively. Select 4 KiB in every case.

### `osfmk/arm64/sleh.c`

- `883` — Exception fault-address mask derived from the unchanged kernel VA width.

### `osfmk/arm64/sptm/arm_init_sptm.c`

- `433`, `439`, `456`, `502` — SPTM-only exception layout, root storage and boot VA width.
- `873`, `1727`, `1731`, `1794` — SPTM-only VM shift selection, hardware table allocation, and managed-RAM rounding.

### `osfmk/arm64/sptm/pmap/pmap.c`

- `124`, `295`, `297`, `299`, `360`, `362`, `364`, `509`, `512`, `791`, `1136`, `1654`, `12336` — SPTM-only root allocation, attributes, geometry exports, low-globals ABI and VA bounds.
- `700`, `3826`, `4217`, `4432`, `4521`, `5657`, `5882`, `6490`, `6880`, `6979`, `7931`, `8567`, `8998`, `10100`, `10463` — SPTM-only VM mapping sizes for accounting, entry, protection, fault handling, unnest and TLBI.
- `6375`, `13162` — SPTM ratio-four TODO and test behavior. This port selects the conventional pmap.
- `11252`, `11269`, `11295`, `11298` — SPTM-only commpage reservation checks and mixed-pmap selection.

### `osfmk/arm64/sptm/pmap/pmap.h`

- `124`, `126`, `225`, `226`, `234`, `235`, `742` — SPTM-only bootstrap budgets, ratio constants, hardware page-number conversion and kernel-protect exception layout.

### `osfmk/arm64/sptm/pmap/pmap_data.c`

- `123`, `129`, `356` — SPTM-only PV batch assertion and initial table-descriptor budget.

### `osfmk/arm64/start.s`

- `288` — Legacy integrity trampoline alignment, skipped by the hybrid build.
- `374`, `393`, `414`, `649`, `657` — Cold mapper table allocation, shortened root indexing, edge leaf stride and the two root offsets.
- `735`, `924` — Align the warm entry and enforce its one-hardware-page limit in the assembler.

### `osfmk/arm64/tlb.h`

- `134`, `155`, `195`, `216` — All-ASID and per-ASID VA invalidation helpers. Native 16 KiB operand rounding is gated out. The fallback stride is hardware page size divided by 4096, hence one.

### `osfmk/kdp/ml/arm/kdp_vm.c`

- `146`, `148`, `149`, `199`, `200`, `254`, `255` — KDP copy lengths stop at the next hardware translation boundary. Offset subtraction and round-up use the same 4096-byte unit for source and destination.

### `osfmk/kern/kalloc.c`

- `2127`, `2142` — Packed array-pointer type position and pointer-width assertion use the stock TTBR1 VA width.

### `osfmk/mach/arm/vm_param.h`

- `45`, `67`, `68`, `70` — Private header inclusion and VM shift selection. Hybrid uses the compile-time maximum shift of 14.
- `298` — Kernel pointer stripping uses the 47-bit TTBR1 width.

### `osfmk/vm/vm_compressor_algorithms.c`

- `246`, `276` — WKdm decompression and compression dispatch on VM page size. The hybrid build selects the 16 KiB implementations.

### `pexpert/pexpert/arm64/H13.h`

- `66` — Board configuration for a different SoC. It uses the native 16 KiB granule.

### `pexpert/pexpert/arm64/H14.h`

- `78` — Board configuration for a different SoC. It uses the native 16 KiB granule.

### `pexpert/pexpert/arm64/H15.h`

- `82` — Board configuration for a different SoC. It uses the native 16 KiB granule.

### `pexpert/pexpert/arm64/H16.h`

- `81` — Board configuration for a different SoC. It uses the native 16 KiB granule.

### `pexpert/pexpert/arm64/H17.h`

- `83` — Board configuration for a different SoC. It uses the native 16 KiB granule.

### `pexpert/pexpert/arm64/VMAPPLE.h`

- `51` — Board geometry documentation for four hardware leaves per software page.

### `san/memory/kasan-arm64.c`

- `153`, `158`, `168`, `183` — Optional KASAN shadow allocator, bounds, clear and fill in hardware-page units.
- `331`, `363` — Shadow population walks hardware pages in normal and early maps.
- `424`, `431`, `491`, `498` — SPTM and conventional KASAN bootstrap account and initialize hardware-sized shadow pages.

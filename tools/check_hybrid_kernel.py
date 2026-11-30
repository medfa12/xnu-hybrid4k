"""Verify the VMAPPLE cold bootstrap and FIQ timer setup in a linked arm64 kernel."""
import argparse
import hashlib
import json
import re
import subprocess
from pathlib import Path


def symbols(kernel, nm):
    output = subprocess.check_output([nm, "-n", kernel], text=True)
    # Darwin nm reports __TEXT_EXEC,__text as S and ordinary __TEXT,__text as T.
    # read_code subsequently requires actual disassembled instructions at the address.
    names = {name: int(address, 16) for address, name in
             re.findall(r"^([0-9a-fA-F]+)\s+[TtSs]\s+(\S+)$", output, re.MULTILINE)}
    for required in ("_start_first_cpu", "_fiq_context_init"):
        if required not in names:
            raise ValueError(f"missing linked symbol {required}")
    return names


def read_code(kernel, objdump, start, end):
    output = subprocess.check_output([objdump, "-d", f"--start-address={start:#x}",
                                      f"--stop-address={end:#x}", kernel], text=True)
    # LLVM releases print either an instruction word or four little-endian bytes.
    rows = {}
    for address, raw in re.findall(
            r"^\s*([\da-fA-F]+):\s+([\da-fA-F]{8}|(?:[\da-fA-F]{2} ){3}[\da-fA-F]{2})\s",
            output, re.MULTILINE):
        rows[int(address, 16)] = (int.from_bytes(bytes.fromhex(raw), "little")
                                  if " " in raw else int(raw, 16))
    if start not in rows:
        raise ValueError(f"no linked code at {start:#x}")
    return rows


def boot_geometry(code, start):
    # This pinned start.s clears both roots, then enters common_start.
    clear = (0xD2804002, 0xD37FF842, 0xF8008420, 0xF1000442, 0x54FFFFC1)
    write = next((pc for pc in sorted(code) if code[pc] == 0xD5182041), None)
    if write is None:
        raise ValueError("missing bootstrap MSR TCR_EL1, x1")
    if not any(tuple(code.get(pc + 4*i) for i in range(len(clear))) == clear
               for pc in range(start, write - 16, 4)):
        raise ValueError("missing two-root clear loop before bootstrap TCR")
    tcr = 0
    for i, lane in enumerate((3, 2, 1, 0)):
        word = code[write - 16 + 4*i]
        if word & 0xFFE0001F != 0xF2800001 | lane << 21:
            raise ValueError("unexpected TCR_EL1 constant materialization")
        tcr |= ((word >> 5) & 0xFFFF) << (lane * 16)
    geometry = (tcr >> 14 & 3, tcr >> 30 & 3, tcr & 63, tcr >> 16 & 63)
    if geometry != (0, 2, 17, 17):
        raise ValueError(f"unexpected bootstrap TCR_EL1={tcr:#x}")
    return tcr


def timer_setup(kernel, objdump, names):
    def function(name):
        start = names[name]
        end = min((v for v in names.values() if v > start), default=start + 4096)
        return read_code(kernel, objdump, start, end)

    code = function("_fiq_context_init")
    helper = "__enable_virtual_timer"
    if helper in names:
        for pc, word in list(code.items()):
            if word & 0x7C000000 == 0x14000000:  # direct B or BL
                imm = word & 0x03FFFFFF
                if pc + 4 * ((imm ^ 0x02000000) - 0x02000000) == names[helper]:
                    code.update(function(helper))
                    break
    registers = {word & ~31 for word in code.values()}
    if 0xD51BE320 not in registers:
        raise ValueError("missing CNTV_CTL_EL0 write in FIQ initialization")
    if registers.intersection({0xD51BE220, 0xD53BE220}):
        raise ValueError("FIQ initialization accesses CNTP_CTL_EL0")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("kernel", type=Path)
    parser.add_argument("--nm", default="nm")
    parser.add_argument("--objdump", default="llvm-objdump")
    args = parser.parse_args()
    names = symbols(args.kernel, args.nm)
    start = names["_start_first_cpu"]
    tcr = boot_geometry(read_code(args.kernel, args.objdump, start, start + 4096), start)
    timer_setup(args.kernel, args.objdump, names)
    print(json.dumps({"kernel_sha256": hashlib.sha256(args.kernel.read_bytes()).hexdigest(),
                      "boot_tcr_el1": hex(tcr), "root_clear_bytes": 8192,
                      "tg0_bytes": 4096, "tg1_bytes": 4096,
                      "fiq_init_writes_cntv_ctl": True, "fiq_init_accesses_cntp_ctl": False}))


if __name__ == "__main__":
    main()

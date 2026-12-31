"""Restore ELF32 ARM SysV dynamic-symbol lookup for pre-API23 Android linkers.

The original code, symbol indices, relocations and model data stay in place.
An appended read-only PT_LOAD replaces the optional build-ID PT_NOTE mapping;
its symbol lookup table replaces the unsupported DT_GNU_HASH dynamic entry.
Only explicitly checked little-endian ARM shared libraries are accepted.
"""
import argparse
import hashlib
import json
import struct
from pathlib import Path


def elf_hash(name):
    value = 0
    for byte in name:
        value = (value << 4) + byte
        high = value & 0xf0000000
        if high:
            value ^= high >> 24
        value &= ~high
    return value & 0xffffffff


def patch(data, needed=None):
    if data[:7] != b'\x7fELF\x01\x01\x01':
        raise ValueError('Expected little-endian ELF32')
    if struct.unpack_from('<HH', data, 16) != (3, 40):
        raise ValueError('Expected ARM shared object')
    phoff = struct.unpack_from('<I', data, 28)[0]
    phsize, phnum, shsize, shnum = struct.unpack_from('<HHHH', data, 42)
    shoff = struct.unpack_from('<I', data, 32)[0]
    if phsize != 32 or shsize != 40 or phnum > 128 or not shnum:
        raise ValueError('Unsupported ELF headers')
    phdrs = [struct.unpack_from('<8I', data, phoff + i * 32) for i in range(phnum)]
    def offset(address):
        for ph in phdrs:
            if ph[0] == 1 and ph[2] <= address < ph[2] + ph[4]:
                return ph[1] + address - ph[2]
        raise ValueError('Unmapped ELF address')
    dynamic = next(ph for ph in phdrs if ph[0] == 2)
    entries = {}
    for cursor in range(dynamic[1], dynamic[1] + dynamic[4], 8):
        tag, value = struct.unpack_from('<II', data, cursor)
        if tag == 0:
            break
        entries[tag] = (cursor, value)
    if 4 in entries:
        return data, {'changed': False, 'reason': 'DT_HASH already present'}
    if 0x6ffffef5 not in entries or 6 not in entries or 5 not in entries or entries.get(11, (0, 0))[1] != 16:
        raise ValueError('Missing expected dynamic symbol tables')
    sections = [struct.unpack_from('<10I', data, shoff + i * 40) for i in range(shnum)]
    dynsym = next(s for s in sections if s[1] == 11)
    if dynsym[9] != 16 or dynsym[3] != entries[6][1] or dynsym[5] % 16:
        raise ValueError('Dynamic symbol metadata mismatch')
    count = dynsym[5] // 16
    if not 1 <= count <= 100000:
        raise ValueError('Unexpected dynamic symbol count')
    gnu_offset = offset(entries[0x6ffffef5][1])
    _, first, _, _ = struct.unpack_from('<4I', data, gnu_offset)
    if not 1 <= first <= count:
        raise ValueError('Unexpected first exported symbol')
    symbols = offset(entries[6][1]); strings = offset(entries[5][1])
    names = []
    for index in range(count):
        name_offset = struct.unpack_from('<I', data, symbols + index * 16)[0]
        if name_offset >= entries[10][1]:
            raise ValueError('Invalid symbol name offset')
        end = data.index(b'\0', strings + name_offset)
        names.append(data[strings + name_offset:end])
    buckets_count = max(1, (count - first) // 3)
    buckets = [0] * buckets_count; chains = [0] * count
    for index in range(count - 1, first - 1, -1):
        bucket = elf_hash(names[index]) % buckets_count
        chains[index] = buckets[bucket]; buckets[bucket] = index
    # Check that the regenerated lookup reaches every original GNU-exported index.
    for expected in range(first, count):
        current = buckets[elf_hash(names[expected]) % buckets_count]
        while current and current != expected:
            current = chains[current]
        if current != expected:
            raise ValueError('Symbol lookup verification failed')
    table = struct.pack('<2I', buckets_count, count) + struct.pack('<%dI' % buckets_count, *buckets) + struct.pack('<%dI' % count, *chains)
    original_string_size = entries[10][1]
    new_strings = None
    if needed:
        if '/' in needed or '\0' in needed or 0x1d not in entries:
            raise ValueError('Expected a simple compatibility-library name and an existing RUNPATH slot')
        new_strings = data[strings:strings + original_string_size] + needed.encode('ascii') + b'\0'
    segment = table + (new_strings or b'')
    align = lambda n: (n + 4095) & ~4095
    start = align(len(data)); virtual = align(max(ph[2] + ph[5] for ph in phdrs if ph[0] == 1))
    note = next((i for i, ph in enumerate(phdrs) if ph[0] == 4), None)
    if note is None:
        raise ValueError('No optional PT_NOTE available; refusing layout changes')
    phdrs[note] = (1, start, virtual, virtual, len(segment), len(segment), 4, 4096)
    # ELF load segments must remain ordered by virtual address.
    indices = [i for i, ph in enumerate(phdrs) if ph[0] == 1]
    loads = sorted((phdrs[i] for i in indices), key=lambda ph: ph[2])
    for index, ph in zip(indices, loads):
        phdrs[index] = ph
    out = bytearray(data)
    out.extend(b'\0' * (start - len(out))); out.extend(segment)
    for index, ph in enumerate(phdrs):
        struct.pack_into('<8I', out, phoff + index * 32, *ph)
    struct.pack_into('<II', out, entries[0x6ffffef5][0], 4, virtual)
    if new_strings is not None:
        struct.pack_into('<II', out, entries[5][0], 5, virtual + len(table))
        struct.pack_into('<II', out, entries[10][0], 10, len(new_strings))
        struct.pack_into('<II', out, entries[0x1d][0], 1, original_string_size)
        for index, section in enumerate(sections):
            if section[1] == 3 and section[3] == entries[5][1]:
                fixed=list(section);fixed[3]=virtual+len(table);fixed[4]=start+len(table);fixed[5]=len(new_strings)
                struct.pack_into('<10I',out,shoff+index*40,*fixed)
    report = {'changed': True, 'dynamic_symbols': count, 'first_exported_symbol': first,
              'lookup_table_bytes': len(table), 'added_load_address': virtual, 'added_dependency': needed,
              'before_sha256': hashlib.sha256(data).hexdigest(),
              'after_sha256': hashlib.sha256(out).hexdigest()}
    return bytes(out), report


def main():
    parser = argparse.ArgumentParser(); parser.add_argument('input', type=Path); parser.add_argument('output', type=Path)
    args = parser.parse_args()
    result, report = patch(args.input.read_bytes())
    args.output.parent.mkdir(exist_ok=True, parents=True); args.output.write_bytes(result)
    print(json.dumps(report, indent=2))


if __name__ == '__main__':
    main()

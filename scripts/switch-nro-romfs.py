#!/usr/bin/env python3
# Copyright (c) 2012- PPSSPP Project.
# This program is free software: you can redistribute it and/or modify
# it under the terms of the GNU General Public License, version 2 or later.

"""Read or replace the RomFS of a Switch homebrew NRO.

    switch-nro-romfs.py list NRO
    switch-nro-romfs.py extract NRO DIRECTORY
    switch-nro-romfs.py replace NRO ROMFS_IMAGE OUTPUT

`replace` keeps the executable, icon and NACP bytes and swaps in a RomFS image
(for example one made by devkitPro's build_romfs), so asset changes such as
translations can ship without rebuilding the code.
"""

import os
import struct
import sys

ASET_HEADER = struct.Struct("<4sI QQ QQ QQ")


def read_nro(data):
	if data[0x10:0x14] != b"NRO0":
		raise SystemExit("Not an NRO file")
	nro_size = struct.unpack_from("<I", data, 0x18)[0]
	magic, version, icon_off, icon_size, nacp_off, nacp_size, romfs_off, romfs_size = ASET_HEADER.unpack_from(data, nro_size)
	if magic != b"ASET":
		raise SystemExit("The NRO has no asset section")
	return nro_size, version, (icon_off, icon_size), (nacp_off, nacp_size), (romfs_off, romfs_size)


def romfs_files(romfs):
	header = struct.unpack_from("<10Q", romfs, 0)
	if header[0] != 0x50:
		raise SystemExit("Unexpected RomFS header size")
	dir_meta_off, file_meta_off, data_off = header[3], header[7], header[9]

	def dir_entry(offset):
		parent, sibling, child_dir, child_file, _, name_len = struct.unpack_from("<6I", romfs, dir_meta_off + offset)
		name = romfs[dir_meta_off + offset + 24:dir_meta_off + offset + 24 + name_len].decode("utf-8")
		return sibling, child_dir, child_file, name

	def file_entry(offset):
		_, sibling, data_offset, data_size, _, name_len = struct.unpack_from("<2I2Q2I", romfs, file_meta_off + offset)
		name = romfs[file_meta_off + offset + 32:file_meta_off + offset + 32 + name_len].decode("utf-8")
		return sibling, data_offset, data_size, name

	none = 0xFFFFFFFF
	stack = [(0, "")]
	while stack:
		offset, prefix = stack.pop()
		_, child_dir, child_file, _ = dir_entry(offset)
		while child_file != none:
			sibling, data_offset, data_size, name = file_entry(child_file)
			start = data_off + data_offset
			yield prefix + name, romfs[start:start + data_size]
			child_file = sibling
		while child_dir != none:
			sibling, _, _, name = dir_entry(child_dir)
			stack.append((child_dir, prefix + name + "/"))
			child_dir = sibling


def main():
	if len(sys.argv) < 3:
		raise SystemExit(__doc__)
	command, nro_path = sys.argv[1], sys.argv[2]
	with open(nro_path, "rb") as f:
		data = f.read()
	nro_size, version, icon, nacp, romfs = read_nro(data)
	romfs_start = nro_size + romfs[0]
	image = data[romfs_start:romfs_start + romfs[1]]

	if command == "list":
		for name, content in sorted(romfs_files(image)):
			print(f"{len(content):10d} {name}")
	elif command == "extract" and len(sys.argv) == 4:
		root = os.path.realpath(sys.argv[3])
		for name, content in romfs_files(image):
			target = os.path.realpath(os.path.join(root, name))
			if not target.startswith(root + os.sep):
				raise SystemExit(f"Unsafe path in RomFS: {name}")
			os.makedirs(os.path.dirname(target), exist_ok=True)
			with open(target, "wb") as f:
				f.write(content)
	elif command == "replace" and len(sys.argv) == 5:
		if romfs_start + romfs[1] != len(data) or romfs[0] < max(icon[0] + icon[1], nacp[0] + nacp[1]):
			raise SystemExit("RomFS is not the last part of this NRO; refusing to rewrite it")
		with open(sys.argv[3], "rb") as f:
			new_romfs = f.read()
		romfs_files_check = dict(romfs_files(new_romfs))
		if not romfs_files_check:
			raise SystemExit("The new RomFS image has no files")
		header = bytearray(data[nro_size:nro_size + ASET_HEADER.size])
		ASET_HEADER.pack_into(header, 0, b"ASET", version, icon[0], icon[1], nacp[0], nacp[1], romfs[0], len(new_romfs))
		output = data[:nro_size] + bytes(header) + data[nro_size + ASET_HEADER.size:romfs_start] + new_romfs
		with open(sys.argv[4], "wb") as f:
			f.write(output)
	else:
		raise SystemExit(__doc__)


if __name__ == "__main__":
	main()

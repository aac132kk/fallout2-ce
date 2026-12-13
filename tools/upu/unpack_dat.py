#!/usr/bin/env python3
"""Fallout 2 DAT2 解包器
格式与 fallout2-ce src/dfile.cc dbaseOpen() 完全一致：
- 文件末尾 8 字节: int32 entries_data_size, int32 dbase_data_size (小端)
- 目录表起始位置 = file_size - entries_data_size - 8
- 表头: int32 entries_count
- 每条目: int32 path_len, path 字节, int32 compressed,
          int32 uncompressed_size, int32 data_size, int32 data_offset
- 数据区基址 base = file_size - dbase_data_size
- compressed == 1 时数据为 zlib 流
"""
import argparse
import os
import struct
import sys
import zlib


def unpack(dat_path: str, out_dir: str) -> None:
    with open(dat_path, 'rb') as f:
        data = f.read()

    file_size = len(data)
    if file_size < 8:
        sys.exit('错误：文件太小，不是 DAT2')

    entries_data_size, dbase_data_size = struct.unpack_from(
        '<ii', data, file_size - 8)
    table_pos = file_size - entries_data_size - 8
    base = file_size - dbase_data_size
    (count,) = struct.unpack_from('<i', data, table_pos)
    pos = table_pos + 4

    n_files = 0
    n_dirs = 0
    first_paths = []

    for i in range(count):
        (path_len,) = struct.unpack_from('<i', data, pos)
        pos += 4
        raw = data[pos:pos + path_len]
        pos += path_len
        path = raw.decode('latin-1')
        compressed, usize, dsize, offset = struct.unpack_from(
            '<iiii', data, pos)
        pos += 16

        if len(first_paths) < 30:
            first_paths.append(path)

        if path.endswith('\\') or path.endswith('/'):
            n_dirs += 1
            continue  # 目录条目，跳过

        # 规范化路径，防穿越
        parts = [p for p in path.replace('\\', '/').split('/')
                 if p not in ('', '.', '..')]
        if not parts:
            continue
        out_path = os.path.join(out_dir, *parts)

        blob = data[base + offset: base + offset + dsize]
        if compressed == 1:
            try:
                blob = zlib.decompress(blob)
            except zlib.error as e:
                print(f'[警告] 解压失败: {path}: {e}')
                continue

        os.makedirs(os.path.dirname(out_path), exist_ok=True)
        with open(out_path, 'wb') as g:
            g.write(blob)
        n_files += 1

    print(f'完成: 共 {count} 条目, 解出 {n_files} 个文件, '
          f'跳过 {n_dirs} 个目录条目 -> {out_dir}')
    print('--- 前 30 条路径(用于确认结构) ---')
    for p in first_paths:
        print(p)


if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('dat', help='DAT2 文件路径')
    ap.add_argument('-o', '--out', default='upu_data', help='输出目录')
    args = ap.parse_args()
    unpack(args.dat, args.out)

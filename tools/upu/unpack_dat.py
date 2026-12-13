#!/usr/bin/env python3
"""Fallout 2 DAT2 解包器 v2.1 —— 自动探测 footer 顺序/条目布局差异"""
import argparse
import io
import os
import struct
import sys
import zipfile
import zlib


def try_parse_table(data, tree_pos, flag_size):
    n = len(data)
    try:
        (count,) = struct.unpack_from('<i', data, tree_pos)
    except struct.error:
        return None
    if not (0 < count <= 1_000_000):
        return None
    pos = tree_pos + 4
    entries = []
    for _ in range(count):
        try:
            (path_len,) = struct.unpack_from('<i', data, pos)
        except struct.error:
            return None
        if not (0 < path_len <= 4096):
            return None
        pos += 4
        if pos + path_len > n:
            return None
        path = data[pos:pos + path_len].decode('latin-1')
        pos += path_len
        try:
            if flag_size == 4:
                compressed, usize, dsize, offset = struct.unpack_from(
                    '<iiii', data, pos)
                pos += 16
            else:  # 1 字节压缩标志变体
                compressed = data[pos]
                usize, dsize, offset = struct.unpack_from('<iii', data, pos + 1)
                pos += 13
        except struct.error:
            return None
        if compressed not in (0, 1):
            return None
        if usize < 0 or dsize < 0 or offset < 0 or usize > 256 * 1024 * 1024:
            return None
        entries.append((path, compressed, usize, dsize, offset))
    if pos != n - 8:  # 目录表必须恰好终止于 footer 之前
        return None
    return entries


def detect_and_parse(data):
    n = len(data)
    a, b = struct.unpack_from('<ii', data, n - 8)
    candidates = [
        {'tree': a, 'base': n - 8 - b, 'flag': 4},
        {'tree': a, 'base': n - 8 - b, 'flag': 1},
        {'tree': b, 'base': n - 8 - a, 'flag': 4},
        {'tree': b, 'base': n - 8 - a, 'flag': 1},
        {'tree': a, 'base': 0, 'flag': 4},
        {'tree': b, 'base': 0, 'flag': 4},
        {'tree': a, 'base': 0, 'flag': 1},
        {'tree': b, 'base': 0, 'flag': 1},
    ]
    for c in candidates:
        tree_pos = n - 8 - c['tree']
        if tree_pos < 0 or tree_pos >= n - 12:
            continue
        entries = try_parse_table(data, tree_pos, c['flag'])
        if entries is None:
            continue
        base = c['base']
        ok = 0
        for path, compressed, usize, dsize, offset in entries[:50]:
            if path.endswith('\\') or path.endswith('/'):
                continue
            start = base + offset
            if start < 0 or start + dsize > n:
                ok = -1
                break
            if compressed == 1 and dsize > 0:
                try:
                    blob = zlib.decompress(data[start:start + dsize])
                    if len(blob) != usize:
                        ok = -1
                        break
                except zlib.error:
                    ok = -1
                    break
            ok += 1
        if ok > 0:
            print(f'[探测] 成功: tree={c["tree"]}, base={base}, '
                  f'flag={c["flag"]}B')
            return entries, base
    return None, None


def unpack(dat_path, out_dir):
    with open(dat_path, 'rb') as f:
        data = f.read()
    n = len(data)

    # ZIP 魔数检查: PK\x03\x04 / 空归档 / 分卷
    if data[:4] in (b'PK\x03\x04', b'PK\x05\x06', b'PK\x07\x08'):
        print('[探测] 这其实是 ZIP 文件, 直接解压...')
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            z.extractall(out_dir)
        print(f'完成 -> {out_dir}')
        return

    entries, base = detect_and_parse(data)
    if entries is None:
        print('[失败] 所有 DAT2 变体均探测失败, 输出诊断信息:')
        print(f'文件大小: {n}')
        print(f'footer 8 字节: {data[n-8:].hex()}')
        print(f'头部 16 字节: {data[:16].hex()}')
        sys.exit(2)

    n_files = 0
    n_dirs = 0
    first_paths = []
    for path, compressed, usize, dsize, offset in entries:
        if len(first_paths) < 30:
            first_paths.append(path)
        if path.endswith('\\') or path.endswith('/'):
            n_dirs += 1
            continue
        parts = [p for p in path.replace('\\', '/').split('/')
                 if p not in ('', '.', '..')]
        if not parts:
            continue
        out_path = os.path.join(out_dir, *parts)
        start = base + offset
        blob = data[start:start + dsize]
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

    print(f'完成: 共 {len(entries)} 条目, 解出 {n_files} 个文件, '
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

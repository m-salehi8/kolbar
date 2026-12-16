import hashlib
import os
import struct
import stat
import zipfile

from .domain import LIMIT, Stop, decode, encode, need, sha


def copy(source, target, limit):
    digest, size = hashlib.sha256(), 0
    with target.open("xb") as out:
        while chunk := source.read(1 << 20):
            size += len(chunk)
            need(size <= limit, "TOO_LARGE")
            out.write(chunk)
            digest.update(chunk)
        out.flush()
        os.fsync(out.fileno())
    return size, digest.hexdigest()


def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def seal(path, manifest, payload):
    manifest.update(
        payload_bytes=payload.stat().st_size, payload_sha256=digest(payload)
    )
    raw = encode(manifest)
    decode(raw, "manifest")
    with zipfile.ZipFile(path, "x", compression=zipfile.ZIP_STORED) as z:
        z.writestr("manifest.json", raw)
        z.write(payload, "payload.bundle")
    return sha(raw)


def unpack(path, payload):
    need(path.stat().st_size <= LIMIT + 70000, "TOO_LARGE")
    try:
        # Bound the directory before ZipFile builds an in-memory entry list.
        with path.open("rb") as src:
            need(path.stat().st_size >= 22 and src.read(4) == b"PK\x03\x04", "ARCHIVE")
            src.seek(-22, 2)
            magic, disk, start, n, count, size, offset, comment = struct.unpack(
                "<4s4H2LH", src.read(22)
            )
            need(
                magic == b"PK\x05\x06"
                and disk == start == comment == 0
                and n == count == 2
                and size <= 4096
                and offset + size + 22 == path.stat().st_size,
                "ARCHIVE",
            )
        with zipfile.ZipFile(path) as z:
            need(
                len(z.filelist) == 2
                and set(z.namelist()) == {"manifest.json", "payload.bundle"},
                "ARCHIVE",
            )
            for i in z.filelist:
                need(
                    i.orig_filename == i.filename
                    and not i.flag_bits & ~0x800
                    and not i.compress_type
                    and i.compress_size == i.file_size
                    and not i.external_attr & 0x10
                    and stat.S_IFMT(i.external_attr >> 16) in (0, stat.S_IFREG),
                    "ARCHIVE",
                )
            need(z.getinfo("manifest.json").file_size <= 65536, "TOO_LARGE")
            raw = z.read("manifest.json")
            m = decode(raw, "manifest")
            with z.open("payload.bundle") as f:
                need(
                    copy(f, payload, LIMIT)
                    == (m["payload_bytes"], m["payload_sha256"]),
                    "BAD_DIGEST",
                )
            return m, sha(raw)
    except (
        zipfile.BadZipFile,
        RuntimeError,
        EOFError,
        ValueError,
        NotImplementedError,
    ):
        raise Stop("ARCHIVE") from None


def publish_file(source, dest):
    # Both files live on the same private volume. link never replaces a file.
    with source.open("rb+") as f:
        os.fsync(f.fileno())
    try:
        os.link(source, dest)
    except FileExistsError:
        need(digest(source) == digest(dest), "FILE_EXISTS")

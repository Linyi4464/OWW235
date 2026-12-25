#!/usr/bin/env python3
"""Verify a TWRP recovery.img built from this device tree.

Checks (all must pass, otherwise exit code 1):
  * Android boot image header matches the OWW235 stock values
    (v2, 4096-byte pages, load addresses, cmdline, OS version / patch level, dtb + recovery_dtbo)
  * the image carries an AVB hash footer whose vbmeta looks like the stock OWW235 recovery footer
    (SHA256_RSA4096, flags 0, rollback index 1 at location 0) with a hash descriptor for "recovery"
    that matches the image data
  * the vbmeta signature is cryptographically valid and was made with the given test key
  * the image fits the recovery partition (64 MiB)

Usage:
  verify_recovery_image.py <recovery.img> [--testkey <testkey_rsa4096.pem>] [--partition-size N]

Standard library only.  Used by .github/workflows/build.yml and usable locally.
"""
import argparse
import base64
import hashlib
import struct
import sys

EXPECT = dict(
    header_version=2,
    page_size=4096,
    kernel_addr=0x00008000,
    ramdisk_addr=0x01000000,
    tags_addr=0x00000100,
    dtb_addr=0x01F00000,
    os_version="11.0.0",
    os_patch_level="2024-03",
    cmdline_prefix="console=ttyMSM0,115200n8 earlycon=msm_geni_serial,0x4a98000 ",
)
PARTITION_DEFAULT = 67108864  # 64 MiB, OWW235 recovery partition
# SHA-256 of the RSA modulus of external/avb/test/data/testkey_rsa4096.pem (the AOSP AVB test key).
# The stock OWW235 A.81 vbmeta / recovery footer are signed with this very key, so a TWRP
# recovery.img must be too - ABL only trusts this public key.
TESTKEY_MODULUS_SHA256 = "36949b827927c883836897ab67eb01360795186cb81faca37ef7de583a1b65b1"
ALG_NAMES = {0: "NONE", 1: "SHA256_RSA2048", 2: "SHA256_RSA4096", 3: "SHA256_RSA8192",
             4: "SHA512_RSA2048", 5: "SHA512_RSA4096", 6: "SHA512_RSA8192"}
# DigestInfo prefix for SHA-256 (RFC 8017, PKCS #1 v1.5)
DIGESTINFO_SHA256 = bytes.fromhex("3031300d060960864801650304020105000420")

failures = []


def check(ok, what):
    print("  [%s] %s" % ("ok" if ok else "FAIL", what))
    if not ok:
        failures.append(what)


# ------------------------------------------------------------------ PEM / DER
def _der_read(buf, pos):
    tag = buf[pos]
    length = buf[pos + 1]
    hdr = 2
    if length & 0x80:
        nbytes = length & 0x7F
        length = int.from_bytes(buf[pos + 2:pos + 2 + nbytes], "big")
        hdr = 2 + nbytes
    return tag, buf[pos + hdr:pos + hdr + length], pos + hdr + length


def pem_rsa_public_key(path):
    """Return (n, e) of an RSA key given a PEM file.

    Understands PKCS#1 private keys (RSAPrivateKey: version, n, e, ...), SubjectPublicKeyInfo
    and bare RSAPublicKey.  Only the public parts are ever read.
    """
    text = open(path, "r", encoding="ascii").read()
    body = "".join(l for l in text.splitlines() if l and not l.startswith("-----"))
    der = base64.b64decode(body)
    tag, seq, _ = _der_read(der, 0)
    assert tag == 0x30, "not a DER SEQUENCE"
    tag, first, pos = _der_read(seq, 0)
    if tag == 0x02:  # RSAPrivateKey: INTEGER version, INTEGER modulus, INTEGER publicExponent, ...
        tag, n, pos = _der_read(seq, pos)
        assert tag == 0x02
        tag, e, _ = _der_read(seq, pos)
        assert tag == 0x02
    elif tag == 0x30:  # SubjectPublicKeyInfo: AlgorithmIdentifier, BIT STRING
        tag, bit, _ = _der_read(seq, pos)
        assert tag == 0x03 and bit[0] == 0, "not a BIT STRING public key"
        tag, rsa, _ = _der_read(bit, 1)
        assert tag == 0x30
        tag, n, rpos = _der_read(rsa, 0)
        assert tag == 0x02
        tag, e, _ = _der_read(rsa, rpos)
        assert tag == 0x02
    else:
        raise SystemExit("unsupported PEM key layout in " + path)
    return int.from_bytes(n, "big"), int.from_bytes(e, "big")


# ------------------------------------------------------------------ boot image
def check_boot_header(d):
    print("boot image header:")
    check(d[:8] == b"ANDROID!", "ANDROID! magic")
    (ksize, kaddr, rsize, raddr, ssize, saddr, tags, page, hv, osver) = struct.unpack_from("<10I", d, 8)
    version = "%d.%d.%d" % ((osver >> 25) & 0x7F, (osver >> 18) & 0x7F, (osver >> 11) & 0x7F)
    patch = "%04d-%02d" % (((osver >> 4) & 0x7F) + 2000, osver & 0xF)
    cmdline = d[64:576].rstrip(b"\x00").decode("ascii", "replace")
    dtbo_size, dtbo_off, hdr_size = struct.unpack_from("<IQI", d, 1632)
    dtb_size, dtb_addr = struct.unpack_from("<IQ", d, 1648) if hv >= 2 else (0, 0)
    print("    header_version=%d header_size=%d page_size=%d" % (hv, hdr_size, page))
    print("    kernel   size=%d addr=0x%08x" % (ksize, kaddr))
    print("    ramdisk  size=%d addr=0x%08x" % (rsize, raddr))
    print("    tags_addr=0x%08x  dtb size=%d addr=0x%08x  recovery_dtbo size=%d" % (tags, dtb_size, dtb_addr, dtbo_size))
    print("    os_version=%s os_patch_level=%s" % (version, patch))
    print("    cmdline=%s" % cmdline)
    check(hv == EXPECT["header_version"], "header_version == %d" % EXPECT["header_version"])
    check(page == EXPECT["page_size"], "page_size == %d" % EXPECT["page_size"])
    check(kaddr == EXPECT["kernel_addr"], "kernel_addr == 0x%08x" % EXPECT["kernel_addr"])
    check(raddr == EXPECT["ramdisk_addr"], "ramdisk_addr == 0x%08x" % EXPECT["ramdisk_addr"])
    check(tags == EXPECT["tags_addr"], "tags_addr == 0x%08x" % EXPECT["tags_addr"])
    check(dtb_addr == EXPECT["dtb_addr"], "dtb_addr == 0x%08x" % EXPECT["dtb_addr"])
    check(version == EXPECT["os_version"] and patch == EXPECT["os_patch_level"],
          "os version / patch level == %s / %s" % (EXPECT["os_version"], EXPECT["os_patch_level"]))
    check(cmdline.startswith(EXPECT["cmdline_prefix"]), "cmdline starts with the stock kernel cmdline")
    check("androidboot.dynamic_partitions=true" in cmdline, "cmdline has androidboot.dynamic_partitions=true")
    check(ksize > 0 and rsize > 0, "kernel and ramdisk are present")
    check(ssize == 0, "no legacy 'second' section")
    check(dtb_size > 0 and dtbo_size > 0, "dtb and recovery_dtbo sections are present")


# ------------------------------------------------------------------ AVB
def check_avb(d, testkey_path, partition_size):
    print("AVB footer / vbmeta:")
    before = len(failures)
    check(len(d) >= 64 and d[-64:-60] == b"AVBf", "AVBf footer magic in the last 64 bytes")
    if len(failures) > before:
        return
    magic, vmaj, vmin, orig, voff, vsize = struct.unpack_from(">4sIIQQQ", d, len(d) - 64)
    print("    original_image_size=%d vbmeta_offset=%d vbmeta_size=%d (footer %d.%d)" % (orig, voff, vsize, vmaj, vmin))
    # layout: [image data, orig bytes][vbmeta at voff, vsize bytes]...padding...[64-byte footer]
    check(orig <= voff and voff + vsize <= len(d) - 64, "vbmeta sits between the image data and the footer")
    v = d[voff:voff + vsize]
    check(v[:4] == b"AVB0", "vbmeta AVB0 magic")
    if len(failures) > before:
        return
    f = struct.unpack_from(">4sIIQQI" + "Q" * 11 + "II48s", v, 0)
    (_, rmaj, rmin, auth_sz, aux_sz, alg, hash_off, hash_sz, sig_off, sig_sz, pk_off, pk_sz,
     pkmd_off, pkmd_sz, desc_off, desc_sz, rollback, flags, rollback_loc, release) = f
    auth = v[256:256 + auth_sz]
    aux = v[256 + auth_sz:256 + auth_sz + aux_sz]
    print("    required_libavb=%d.%d algorithm=%s flags=%d rollback=%d rollback_index_location=%d release=%r" %
          (rmaj, rmin, ALG_NAMES.get(alg, alg), flags, rollback, rollback_loc, release.rstrip(b"\x00").decode("ascii", "replace")))
    check(alg == 2, "algorithm is SHA256_RSA4096")
    # The footer must look exactly like the stock OWW235 A.81 recovery footer to ABL:
    # SHA256_RSA4096, flags 0, rollback index 1 at location 0, signed with the AOSP test key.
    # (BOARD_AVB_MAKE_VBMETA_IMAGE_ARGS "--flags 3" and *_ROLLBACK_INDEX_LOCATION only affect
    # vbmeta.img, which this recovery-only build does not generate; build/make/core/Makefile's
    # add_hash_footer passes just --algorithm/--key/--rollback_index to the recovery footer.)
    check(flags == 0, "vbmeta flags == 0 (same as the stock recovery footer)")
    check(rollback == 1 and rollback_loc == 0, "rollback index == 1 at location 0 (same as stock)")

    # signature + hash over header || auxiliary data
    header = v[:256]
    hash_field = auth[hash_off:hash_off + hash_sz]
    sig = auth[sig_off:sig_off + sig_sz]
    check(hashlib.sha256(header + aux).digest() == hash_field, "authentication hash == SHA256(header + aux)")
    pk = aux[pk_off:pk_off + pk_sz]
    key_bits, = struct.unpack_from(">I", pk, 0)
    n_len = key_bits // 8
    n = int.from_bytes(pk[8:8 + n_len], "big")
    mod_sha256 = hashlib.sha256(pk[8:8 + n_len]).hexdigest()
    print("    embedded key: %d bits, modulus sha256=%s" % (key_bits, mod_sha256))
    em = pow(int.from_bytes(sig, "big"), 65537, n).to_bytes(n_len, "big")
    expected = b"\x00\x01" + b"\xff" * (n_len - 3 - len(DIGESTINFO_SHA256) - 32) + b"\x00" + DIGESTINFO_SHA256 + hash_field
    check(em == expected, "RSA PKCS#1 v1.5 signature over the authentication hash is valid (embedded key, e=65537)")
    check(mod_sha256 == TESTKEY_MODULUS_SHA256, "signing key is the AOSP test key testkey_rsa4096.pem (modulus sha256)")

    if testkey_path:
        tn, te = pem_rsa_public_key(testkey_path)
        tn_len = (tn.bit_length() + 7) // 8
        t_sha = hashlib.sha256(tn.to_bytes(tn_len, "big")).hexdigest()
        print("    test key:     %d bits, modulus sha256=%s  (%s)" % (tn.bit_length(), t_sha, testkey_path))
        check(t_sha == mod_sha256 and te == 65537, "image is signed with the TEST key (modulus identical)")
        em2 = pow(int.from_bytes(sig, "big"), te, tn).to_bytes(tn_len, "big")
        exp2 = b"\x00\x01" + b"\xff" * (tn_len - 3 - len(DIGESTINFO_SHA256) - 32) + b"\x00" + DIGESTINFO_SHA256 + hash_field
        check(em2 == exp2, "signature verifies with the test key")

    # descriptors: hash descriptor for "recovery"
    p = desc_off
    end = desc_off + desc_sz
    found = 0
    while p + 16 <= end:
        tag, nb = struct.unpack_from(">QQ", aux, p)
        body = aux[p + 16:p + 16 + nb]
        if tag == 2:
            img_sz, = struct.unpack_from(">Q", body, 0)
            for halen in (32, 128):
                pl, sl, dl, dfl = struct.unpack_from(">IIII", body, 8 + halen)
                data_off = 8 + halen + 16 + 60
                if data_off + pl + sl + dl <= len(body) and data_off + pl + sl + dl + 7 >= len(body) and pl and sl + dl:
                    break
            halg = body[8:8 + halen].rstrip(b"\x00 ").decode("ascii", "replace")
            q = data_off
            pname = body[q:q + pl].decode("ascii", "replace"); q += pl
            salt = body[q:q + sl]; q += sl
            digest = body[q:q + dl]
            print("    hash descriptor: partition=%r image_size=%d alg=%s flags=%d" % (pname, img_sz, halg, dfl))
            if pname == "recovery":
                found += 1
                calc = hashlib.new(halg, salt + d[:img_sz]).hexdigest()
                check(calc == digest.hex(), "hash descriptor 'recovery' matches the first %d bytes of the image" % img_sz)
                check(img_sz == voff, "hashed image size == vbmeta offset (vbmeta sits right after the hashed data)")
        elif tag == 0:
            klen, vlen = struct.unpack_from(">QQ", body, 0)
            print("    property: %s=%s" % (body[16:16 + klen].decode("ascii", "replace"), body[16 + klen:16 + klen + vlen].decode("ascii", "replace")))
        p += 16 + nb
    check(found == 1, "exactly one hash descriptor for 'recovery'")
    check(len(d) <= partition_size, "image size %d fits the recovery partition (%d bytes)" % (len(d), partition_size))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("image")
    ap.add_argument("--testkey", help="PEM public key the image must be signed with (AOSP testkey_rsa4096.pem)")
    ap.add_argument("--partition-size", type=int, default=PARTITION_DEFAULT)
    a = ap.parse_args()
    d = open(a.image, "rb").read()
    print("image: %s (%d bytes)" % (a.image, len(d)))
    print("sha256: %s" % hashlib.sha256(d).hexdigest())
    check_boot_header(d)
    check_avb(d, a.testkey, a.partition_size)
    print()
    if failures:
        print("RESULT: FAILED (%d check(s) failed)" % len(failures))
        for f in failures:
            print("  - " + f)
        return 1
    print("RESULT: OK" + (" - signed with the test key" if a.testkey else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())

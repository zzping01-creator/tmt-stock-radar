"""加密存库（行业跟踪等不能公开的数据）。浏览器端解密见 assets/vault.js。

data/industry_db/vault.json：
  pub   RSA-3072 公钥（SPKI DER, base64）——加密只用它，不需要口令
  priv  {salt, iter, iv, ct}：PKCS8 私钥，用 PBKDF2-SHA256(口令) 派生的 AES-256-GCM 密钥加密
每个数据文件 <名>.enc.json：{v, key: RSA-OAEP-SHA256 包起来的随机 AES 密钥, iv, ct: AES-256-GCM 密文}

    ZZ_VAULT_PASS=口令 python -I scripts/vault.py init          # 第一次：生成密钥对
    ZZ_VAULT_PASS=旧 ZZ_VAULT_NEW=新 python -I scripts/vault.py rekey   # 换口令（数据文件不用重做）
"""
import base64
import json
import os
import sys
from pathlib import Path

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC

ROOT = Path(__file__).resolve().parent.parent
VAULT = ROOT / "data" / "industry_db" / "vault.json"
ITER = 600_000
b64 = lambda b: base64.b64encode(b).decode()
ub64 = base64.b64decode
OAEP = padding.OAEP(mgf=padding.MGF1(hashes.SHA256()), algorithm=hashes.SHA256(), label=None)


def _kdf(pw, salt, it):
    return PBKDF2HMAC(algorithm=hashes.SHA256(), length=32, salt=salt, iterations=it).derive(pw.encode())


def _wrap_priv(der, pw):
    salt, iv = os.urandom(16), os.urandom(12)
    return {"salt": b64(salt), "iter": ITER, "iv": b64(iv), "ct": b64(AESGCM(_kdf(pw, salt, ITER)).encrypt(iv, der, None))}


def _unwrap_priv(p, pw):
    der = AESGCM(_kdf(pw, ub64(p["salt"]), p["iter"])).decrypt(ub64(p["iv"]), ub64(p["ct"]), None)
    return serialization.load_der_private_key(der, password=None)


def init(pw):
    if VAULT.exists():
        sys.exit("vault.json 已存在；换口令用 rekey")
    k = rsa.generate_private_key(public_exponent=65537, key_size=3072)
    der = k.private_bytes(serialization.Encoding.DER, serialization.PrivateFormat.PKCS8, serialization.NoEncryption())
    pub = k.public_key().public_bytes(serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)
    VAULT.parent.mkdir(parents=True, exist_ok=True)
    VAULT.write_text(json.dumps({"v": 1, "alg": "RSA-OAEP-256 + AES-256-GCM", "pub": b64(pub), "priv": _wrap_priv(der, pw)}, indent=1))
    print("vault.json 已生成")


def rekey(old, new):
    v = json.loads(VAULT.read_text())
    k = _unwrap_priv(v["priv"], old)
    der = k.private_bytes(serialization.Encoding.DER, serialization.PrivateFormat.PKCS8, serialization.NoEncryption())
    v["priv"] = _wrap_priv(der, new)
    VAULT.write_text(json.dumps(v, indent=1))
    print("口令已更换")


def encrypt_to(obj, path):
    v = json.loads(VAULT.read_text())
    pub = serialization.load_der_public_key(ub64(v["pub"]))
    key, iv = AESGCM.generate_key(256), os.urandom(12)
    ct = AESGCM(key).encrypt(iv, json.dumps(obj, ensure_ascii=False, separators=(",", ":")).encode(), None)
    Path(path).write_text(json.dumps({"v": 1, "key": b64(pub.encrypt(key, OAEP)), "iv": b64(iv), "ct": b64(ct)}))


def decrypt_file(path, pw):
    v = json.loads(VAULT.read_text())
    priv = _unwrap_priv(v["priv"], pw)
    e = json.loads(Path(path).read_text())
    key = priv.decrypt(ub64(e["key"]), OAEP)
    return json.loads(AESGCM(key).decrypt(ub64(e["iv"]), ub64(e["ct"]), None))


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    if cmd == "init":
        init(os.environ["ZZ_VAULT_PASS"])
    elif cmd == "rekey":
        rekey(os.environ["ZZ_VAULT_PASS"], os.environ["ZZ_VAULT_NEW"])
    else:
        print(__doc__)

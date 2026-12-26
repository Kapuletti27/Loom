import hashlib
from pathlib import Path
import urllib.request

source = "https://raw.githubusercontent.com/notofonts/noto-fonts/ffebf8c1ee449e544955a7e813c54f9b73848eac/hinted/ttf"
expected = {
    "NotoSans": "b85c38ecea8a7cfb39c24e395a4007474fa5a4fc864f6ee33309eb4948d232d5",
    "NotoSansArabic": "ceea25b464a656dc3b26849bab9356740401af62aedf1bfa8b7f0d9b75925b1b",
    "NotoSansHebrew": "a7fa16fffb27bedb060a0866267c29e9859aeb9c21cc33f5b3aaf6eb062eca85",
    "NotoSansThai": "404ddfb5ed0aaa6b6ec8a85700d682978992062d67da93903967b56cbd9a4acc",
    "NotoSansDevanagari": "385e78e6359a9d88a0f243d53b1209d7548361ba2194e2b9ec779bcaa7e8949d"
}
target = Path("fonts")
target.mkdir(exist_ok=True)
for family, checksum in expected.items():
    path = target / (family + ".ttf")
    if path.is_file():
        data = path.read_bytes()
    else:
        with urllib.request.urlopen(f"{source}/{family}/{family}-Regular.ttf", timeout=45) as response:
            data = response.read(2_000_000)
    if hashlib.sha256(data).hexdigest() != checksum:
        raise ValueError("Unexpected font content for " + family)
    if not path.exists():
        path.write_bytes(data)
    print(f"{family}: {checksum}")

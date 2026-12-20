import pikepdf, getpass, os

path = input("Drag the PDF here, then press Enter: ").strip()
path = path.strip("'\"").replace("\\", "")
password = getpass.getpass("PDF password: ")

out = os.path.expanduser("/Users/benlominyo/.openclaw/workspace/mpesa_import/data/statements/unlocked_2026")
with pikepdf.open(path, password=password) as pdf:
    pdf.save(out)
print("Saved to", out)
